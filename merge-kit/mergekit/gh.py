"""Read-only GitHub API calls through the `gh` CLI. Every call returns None when offline or denied.

MERGEKIT_GH_FIXTURE=<dir> replaces the network with <dir>/<path with / -> __>.json (tests).
"""
import json, os, re, subprocess

OWN = {"weiscadence", "jiggy-cadence"}  # our accounts: their repos are ours, their PRs are ours


def api(path):
    fx = os.environ.get("MERGEKIT_GH_FIXTURE")
    if fx:
        p = os.path.join(fx, re.sub(r"[/?&=:]+", "__", path.strip("/")) + ".json")
        return json.load(open(p)) if os.path.exists(p) else None
    gh = os.environ.get("MERGEKIT_REAL_GH", "gh")
    try:
        r = subprocess.run([gh, "api", "-H", "Accept: application/vnd.github+json", path],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def owner_repo(url):
    """`git@github.com:o/r.git` / `https://github.com/o/r` -> `o/r`; anything else -> None."""
    m = re.search(r"github\.com[:/]+([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", (url or "").strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def merged_pr_count(repo, author):
    """Number of merged PRs by `author` in `repo`, or None when unknown."""
    d = api(f"search/issues?q=repo:{repo}+is:pr+is:merged+author:{author}&per_page=1")
    return d.get("total_count") if isinstance(d, dict) else None


def open_pr_for_branch(repo, head_owner, branch):
    d = api(f"repos/{repo}/pulls?head={head_owner}:{branch}&state=open")
    if isinstance(d, list):
        return d[0] if d else {}
    return None


def outside_feedback(repo, pr):
    """Logins other than the PR author (and bots) that reviewed or commented, or None when unknown."""
    author = (pr.get("user") or {}).get("login")
    n = pr.get("number")
    who = set()
    for path in (f"repos/{repo}/pulls/{n}/reviews", f"repos/{repo}/pulls/{n}/comments", f"repos/{repo}/issues/{n}/comments"):
        d = api(path)
        if d is None:
            return None
        for x in d:
            u = (x.get("user") or {})
            if u.get("login") and u["login"] != author and u.get("type") != "Bot" and not u["login"].endswith("[bot]"):
                who.add(u["login"])
    return who
