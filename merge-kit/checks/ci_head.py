"""ci_head: the repo's local CI ran green on this exact commit (PLAYBOOK step 4; mpmath#1241, TauCeti#47588).

  A1 no `merge-kit attest <repo-dir> --cmd "..."` record with exit 0 for HEAD -> ask.
     A green record made with uncommitted changes -> ask (the tree that passed is not the commit).
  Attestations live in <repo-dir>/.merge-kit/attest/<sha>.json; a new commit has none.
"""
import subprocess
from mergekit import gate
from mergekit.context import finding

NAME = "ci_head"
RUBRIC = "ci"


def run(ctx):
    if not ctx.repo_dir:
        return []
    sha = subprocess.run(["git", "-C", ctx.repo_dir, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    runs = gate.attestations(ctx.repo_dir, sha)
    green = [r for r in runs if r.get("exit") == 0 and not r.get("dirty")]
    want = (ctx.profile.get("ci") or {}).get("local") or []
    hint = f" (profile CI: {'; '.join(want[:2])})" if want else ""
    if green:
        return [finding(NAME, RUBRIC, "", 0, f"CI attested green on {sha[:12]}: " + "; ".join(r["cmd"] for r in green)[:200], "info")]
    if any(r.get("exit") == 0 for r in runs):
        return [finding(NAME, RUBRIC, "", 0, f"the green attestation on {sha[:12]} was made with uncommitted changes; commit, then re-attest", "ask")]
    last = runs[-1] if runs else None
    msg = (f"last attestation on {sha[:12]} failed (exit {last['exit']}: `{last['cmd']}`)" if last
           else f"no CI attestation for HEAD {sha[:12]}: run `merge-kit attest <repo-dir> --cmd \"...\"`{hint}")
    return [finding(NAME, RUBRIC, "", 0, msg, "ask")]


def selftest():
    import os, shutil, tempfile
    from mergekit.context import Context
    d = tempfile.mkdtemp(prefix="mk-ci-")
    try:
        g = lambda *a: subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, check=True)
        g("init", "-q"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
        open(os.path.join(d, "a"), "w").write("1\n"); g("add", "a"); g("commit", "-qm", "c1")
        ctx = Context("t/t", {}, [], repo_dir=d)
        assert run(ctx)[0]["severity"] == "ask"
        assert gate.attest(d, "false")["exit"] == 1 and run(ctx)[0]["severity"] == "ask"
        assert gate.attest(d, "true")["exit"] == 0 and run(ctx)[0]["severity"] == "info", run(ctx)
        open(os.path.join(d, "a"), "w").write("2\n"); g("commit", "-qam", "c2")
        assert run(ctx)[0]["severity"] == "ask"                 # new commit: the old record does not count
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return "ok"
