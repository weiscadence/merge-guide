"""necessity: every non-test hunk is needed, i.e. some test fails without it (mpmath#1241, tessera#1277).

  N1 for each non-test hunk of the diff vs base, revert that hunk alone in a temporary worktree and
     run the profile's `ci.mutation_cmd` (a fast test command; per-hunk `ci.mutation_timeout`
     seconds, default 300; `{tests}` in the command becomes the diff's test files). Tests still green -> ask: the hunk needs a test or must go.
     A timeout, a failure to revert, or an exit code outside `ci.mutation_fail_codes` (for pytest [1];
     2-5 mean the run broke, not that a test failed) -> maybe. The command first runs on unmodified
     HEAD (after `ci.mutation_setup`, if any); a failing baseline makes the whole check a `maybe`.
  Runs tests, so it is opt-in: only with `--mutation` (or `gate`, where it is required when the
  profile defines `ci.mutation_cmd`). Otherwise it emits one `skipped` info finding.
  Every inconclusive result carries `skipped`, so `gate` does not pass on it.
  Hunks are reverted whole; an added non-test file is "reverted" by deleting it.
"""
import os, re, shutil, subprocess, tempfile
from mergekit.context import finding, is_test

NAME = "necessity"
RUBRIC = "tests"
CODE_EXT = (".py", ".pyx", ".c", ".h", ".cc", ".cpp", ".rs", ".go", ".g", ".gi", ".gd", ".jl", ".lean", ".ml",
            ".ts", ".js", ".java", ".hs", ".rb")
MAX_HUNKS = 25


def _git(d, *a, **kw):
    return subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, **kw)


def split_patch(patch):
    """File header + list of hunk texts from a `git diff -U0` patch for one file."""
    lines = patch.splitlines(keepends=True)
    hdr, hunks, cur = [], [], None
    for l in lines:
        if l.startswith("@@"):
            cur = [l]; hunks.append(cur)
        elif cur is None:
            hdr.append(l)
        else:
            cur.append(l)
    return "".join(hdr), ["".join(h) for h in hunks]


def targets(ctx):
    out = []
    for f in ctx.files:
        if f.status == "removed" or is_test(f.name, ctx.profile) or not f.name.endswith(CODE_EXT):
            continue
        if f.status == "added":
            out.append((f.name, 1, None)); continue
        hdr, hunks = split_patch(f.patch)
        for h in hunks:
            start = int(re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", h).group(1))
            out.append((f.name, start, hdr + h))
    return out


def run(ctx):
    ci = ctx.profile.get("ci") or {}
    cmd = ci.get("mutation_cmd")
    if not cmd:
        return []
    if not ctx.opts.get("mutation"):
        return [dict(finding(NAME, RUBRIC, "", 0, f"skipped (opt-in: --mutation runs `{cmd}` once per non-test hunk)", "info"), skipped=True)]
    if not ctx.repo_dir:
        return []
    tmo = int(ci.get("mutation_timeout", 300))
    tests = [f.name for f in ctx.files if f.status != "removed" and is_test(f.name, ctx.profile)]
    if "{tests}" in cmd:
        import shlex
        cmd = cmd.replace("{tests}", " ".join(shlex.quote(t) for t in tests) or ci.get("mutation_default_tests", "."))
    tg = targets(ctx)
    out = []
    if len(tg) > MAX_HUNKS:
        out.append(finding(NAME, RUBRIC, "", 0, f"{len(tg)} non-test hunks; only the first {MAX_HUNKS} were mutated", "maybe"))
        tg = tg[:MAX_HUNKS]
    wt = tempfile.mkdtemp(prefix="merge-kit-mut-")
    os.rmdir(wt)
    r = _git(ctx.repo_dir, "worktree", "add", "-q", "--detach", wt, "HEAD")
    if r.returncode != 0:
        return [finding(NAME, RUBRIC, "", 0, "could not create a worktree: " + r.stderr.strip()[:200], "maybe")]
    setup = ci.get("mutation_setup")
    fail_codes = ci.get("mutation_fail_codes")
    failed = (lambda rc: rc in fail_codes) if fail_codes else (lambda rc: rc != 0)

    def reset():
        _git(wt, "checkout", "-q", "--", "."); _git(wt, "clean", "-qfd")
        if setup:
            subprocess.run(["bash", "-c", setup], cwd=wt, capture_output=True, text=True)

    try:
        # baseline: the unmodified HEAD must pass, or no hunk result means anything
        reset()
        try:
            b = subprocess.run(["nice", "-n", "19", "bash", "-c", cmd], cwd=wt, capture_output=True, text=True, timeout=tmo)
            brc, btail = b.returncode, (b.stdout + b.stderr)[-300:]
        except subprocess.TimeoutExpired:
            brc, btail = 124, "timeout"
        if brc != 0:
            return [dict(finding(NAME, RUBRIC, "", 0, f"baseline failed: `{cmd}` exits {brc} on unmodified HEAD, so the hunk test is inconclusive",
                                 "maybe", evidence=[btail.strip().splitlines()[-1] if btail.strip() else ""]), skipped=True)]
        for name, line, patch in tg:
            reset()
            if patch is None:
                os.remove(os.path.join(wt, name))
            else:
                ap = subprocess.run(["git", "-C", wt, "apply", "-R", "--unidiff-zero", "-"], input=patch, capture_output=True, text=True)
                if ap.returncode != 0:
                    out.append(dict(finding(NAME, RUBRIC, name, line, "could not revert this hunk alone: " + ap.stderr.strip()[:160], "maybe"), skipped=True))
                    continue
            what = "file deleted" if patch is None else "hunk reverted"
            try:
                t = subprocess.run(["nice", "-n", "19", "bash", "-c", cmd], cwd=wt, capture_output=True, text=True, timeout=tmo)
            except subprocess.TimeoutExpired:
                out.append(dict(finding(NAME, RUBRIC, name, line, f"tests timed out ({tmo}s) with this hunk reverted", "maybe"), skipped=True))
                continue
            if t.returncode != 0 and not failed(t.returncode):
                out.append(dict(finding(NAME, RUBRIC, name, line, f"inconclusive: `{cmd}` exited {t.returncode} with this {what} "
                                        f"(not a test failure code {fail_codes})", "maybe"), skipped=True))
                continue
            if t.returncode == 0:
                out.append(finding(NAME, RUBRIC, name, line, f"tests still pass with this {what}: add a test that needs it, or drop it", "ask",
                                   evidence=[f"`{cmd}` exit 0"]))
            else:
                out.append(finding(NAME, RUBRIC, name, line, f"needed: tests fail with this {what} (exit {t.returncode})", "info"))
    finally:
        _git(ctx.repo_dir, "worktree", "remove", "--force", wt)
        shutil.rmtree(wt, ignore_errors=True)
    return out


def selftest():
    from mergekit.context import from_git, Context
    d = tempfile.mkdtemp(prefix="mk-nec-")
    try:
        g = lambda *a: subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, check=True)
        g("init", "-q"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
        open(os.path.join(d, "lib.py"), "w").write("def f(x):\n    return x\n\n\ndef g(x):\n    return x\n")
        os.makedirs(os.path.join(d, "tests"))
        open(os.path.join(d, "tests", "test_lib.py"), "w").write("from lib import f\nassert f(2) == 2\n")
        g("add", "."); g("commit", "-qm", "base")
        open(os.path.join(d, "lib.py"), "w").write("def f(x):\n    return x + 1\n\n\ndef g(x):\n    return x * 1\n")
        open(os.path.join(d, "tests", "test_lib.py"), "w").write("from lib import f\nassert f(2) == 3\n")
        g("commit", "-qam", "change")
        prof = {"ci": {"mutation_cmd": "PYTHONPATH=. python3 tests/test_lib.py", "mutation_timeout": 60}}
        ctx = from_git(d, "HEAD~1", prof)
        assert run(ctx)[0].get("skipped"), "must skip without --mutation"
        ctx.opts["mutation"] = True
        fs = run(ctx)
        asks = [x for x in fs if x["severity"] == "ask"]
        need = [x for x in fs if x["msg"].startswith("needed")]
        assert len(asks) == 1 and asks[0]["line"] == 6, fs   # g's hunk is not needed by any test
        assert len(need) == 1 and need[0]["line"] == 2, fs   # f's hunk is
        assert run(Context("t/t", {}, [])) == []             # no mutation_cmd: nothing
        ctx.profile = {"ci": {"mutation_cmd": "python3 tests/test_lib.py"}}   # import fails: baseline broken
        fs = run(ctx)
        assert len(fs) == 1 and fs[0].get("skipped") and "baseline" in fs[0]["msg"], fs
        ctx.profile = {"ci": {"mutation_cmd": "PYTHONPATH=. python3 tests/test_lib.py || exit 4", "mutation_fail_codes": [1]}}
        fs = run(ctx)
        assert [(x["line"], bool(x.get("skipped"))) for x in fs] == [(2, True), (6, False)], fs   # exit 4 is not a test failure
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return "ok"
