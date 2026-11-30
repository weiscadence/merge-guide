"""rewrite: no history rewrite once someone else has looked at the PR (mpmath#1241).

  W1 an open PR exists for this branch, someone other than its author (and not a bot) reviewed or
     commented, and local HEAD is not a descendant of the PR's current remote head -> ask: pushing
     would need a force-push. Add new commits on top instead.
     PR head not fetched locally -> ask too (cannot show it is an ancestor; `git fetch` it first).
  No PR, or a PR nobody else touched -> nothing. Offline -> maybe.
  Branch: `--branch` or the checked-out branch; head owner: `--author` (default weiscadence).
"""
import subprocess
from mergekit import gh
from mergekit.context import finding

NAME = "rewrite"
RUBRIC = "process"


def _git(d, *a):
    return subprocess.run(["git", "-C", d, *a], capture_output=True, text=True)


def run(ctx):
    if not ctx.repo_dir or not ctx.repo:
        return []
    branch = ctx.opts.get("branch") or _git(ctx.repo_dir, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if not branch or branch == "HEAD":
        return []
    author = ctx.opts.get("author") or "weiscadence"
    if ctx.opts.get("offline"):
        return [finding(NAME, RUBRIC, "", 0, "offline: could not check whether a reviewed PR exists for this branch", "maybe")]
    pr = ctx.opts["pr"] if "pr" in ctx.opts else gh.open_pr_for_branch(ctx.repo, author, branch)
    if pr is None:
        return [finding(NAME, RUBRIC, "", 0, "could not read open PRs for this branch (API)", "maybe")]
    if not pr:
        return []
    who = ctx.opts["feedback"] if "feedback" in ctx.opts else gh.outside_feedback(ctx.repo, pr)
    if who is None:
        return [finding(NAME, RUBRIC, "", 0, f"PR #{pr['number']}: could not read reviews/comments", "maybe")]
    if not who:
        return []
    rhead = pr["head"]["sha"]
    have = _git(ctx.repo_dir, "cat-file", "-e", rhead + "^{commit}").returncode == 0
    if have and _git(ctx.repo_dir, "merge-base", "--is-ancestor", rhead, "HEAD").returncode == 0:
        return [finding(NAME, RUBRIC, "", 0, f"PR #{pr['number']}: HEAD extends the reviewed head {rhead[:12]} (new commits only)", "info")]
    why = "is not a descendant of" if have else "cannot be shown to extend (not fetched)"
    return [finding(NAME, RUBRIC, "", 0, f"PR #{pr['number']} has reviews/comments from {len(who)} other account(s) and HEAD {why} its "
                    f"remote head {rhead[:12]}: pushing needs a force-push. Add new commits on top instead", "ask")]


def selftest():
    import os, shutil, tempfile
    from mergekit.context import from_git
    d = tempfile.mkdtemp(prefix="mk-rw-")
    try:
        g = lambda *a: subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, check=True).stdout.strip()
        g("init", "-q", "-b", "fix"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
        open(os.path.join(d, "a"), "w").write("1\n"); g("add", "a"); g("commit", "-qm", "base")
        open(os.path.join(d, "a"), "w").write("2\n"); g("commit", "-qam", "pr")
        pushed = g("rev-parse", "HEAD")
        ctx = from_git(d, "HEAD~1", {"repo": "o/r"})
        ctx.opts.update(pr={"number": 7, "head": {"sha": pushed}}, feedback={"rev"})
        open(os.path.join(d, "a"), "w").write("3\n"); g("commit", "-qam", "more")
        assert run(ctx)[0]["severity"] == "info", run(ctx)      # new commit on top: fine
        g("reset", "-q", "--hard", "HEAD~2"); open(os.path.join(d, "a"), "w").write("4\n"); g("commit", "-qam", "squashed")
        assert run(ctx)[0]["severity"] == "ask", run(ctx)       # rewritten: ask
        ctx.opts["feedback"] = set()
        assert run(ctx) == []                                    # nobody looked yet
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return "ok"
