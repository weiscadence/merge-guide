"""core_surface: a first contribution stays off the repo's core (gap#6905).

  C1 the diff touches a path matching the profile's `core_paths.globs` (kernel, compiler, runtime,
     core library) and our account has no merged PR in the repo -> ask. A first PR is judged on its
     trust surface; find a library-only route or another issue.
     Unknown merged count (offline, API denied) -> maybe.
  Author: `--author` (default weiscadence). The profile's `core_paths.note` is shown with the finding.
"""
import fnmatch
from mergekit import gh
from mergekit.context import finding

NAME = "core_surface"
RUBRIC = "policy"


def touched(ctx):
    globs = ((ctx.profile.get("core_paths") or {}).get("globs")) or []
    return [f.name for f in ctx.files if any(fnmatch.fnmatch(f.name, g) for g in globs)]


def run(ctx):
    hit = touched(ctx)
    if not hit:
        return []
    cp = ctx.profile.get("core_paths") or {}
    author = ctx.opts.get("author") or "weiscadence"
    n = ctx.opts["merged_prs"] if "merged_prs" in ctx.opts else (None if ctx.opts.get("offline") or not ctx.repo
                                                                   else gh.merged_pr_count(ctx.repo, author))
    ev = hit[:5] + ([cp["note"]] if cp.get("note") else [])
    if n is None:
        return [finding(NAME, RUBRIC, hit[0], 0, f"touches core paths ({len(hit)} file(s)); could not tell whether {author} has a merged PR here",
                        "maybe", evidence=ev)]
    if n == 0:
        return [finding(NAME, RUBRIC, hit[0], 0, f"first contribution (0 merged PRs by {author}) touches core paths ({len(hit)} file(s)): "
                        "find a library-only route or another issue", "ask", evidence=ev)]
    return [finding(NAME, RUBRIC, hit[0], 0, f"touches core paths; {author} has {n} merged PR(s) here", "info")]


def selftest():
    from mergekit.context import Context, File
    prof = {"core_paths": {"globs": ["src/*", "kernel/**"], "source": "t"}}
    files = [File("src/streams.c", "modified", "", "x\n"), File("lib/files.gi", "modified", "", "y\n")]
    c = Context("t/t", prof, files)
    c.opts["merged_prs"] = 0
    assert run(c)[0]["severity"] == "ask", run(c)
    c.opts["merged_prs"] = 3
    assert run(c)[0]["severity"] == "info"
    del c.opts["merged_prs"]; c.opts["offline"] = True
    assert run(c)[0]["severity"] == "maybe"
    assert run(Context("t/t", prof, files[1:])) == []
    return "ok"
