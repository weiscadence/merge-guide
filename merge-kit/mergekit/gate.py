"""Attestations, pass stamps and the push/PR guard.

  attest   runs the repo's CI command on HEAD, records sha + exit code + log tail in <repo>/.merge-kit/attest/
  stamp    written by `gate` when no `ask` fired; keyed by (upstream repo, HEAD sha), so any new commit
           has no stamp
  guard    decides whether a push or a `gh pr create/ready` may go ahead (pre-push hook, gh wrapper)

State lives in $MERGE_KIT_STATE (default: $XDG_STATE_HOME/merge-kit, else <home>/.local/state/merge-kit).
Override: MERGE_KIT_OVERRIDE="<reason>" lets one action through and appends a line to
$MERGE_KIT_OVERRIDE_LOG (default <state>/overrides.log). An empty reason is not an override.
"""
import datetime, json, os, subprocess, sys
from . import gh

ZERO = "0" * 40


def state_dir():
    d = os.environ.get("MERGE_KIT_STATE") or os.path.join(
        os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"), "merge-kit")
    os.makedirs(d, exist_ok=True)
    return d


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def git(repo_dir, *a):
    return subprocess.run(["git", "-C", repo_dir, *a], capture_output=True, text=True)


def head(repo_dir):
    return git(repo_dir, "rev-parse", "HEAD").stdout.strip()


# ---------- attest ----------

def attest_dir(repo_dir):
    d = os.path.join(repo_dir, ".merge-kit", "attest")
    os.makedirs(d, exist_ok=True)
    return d


def attest(repo_dir, cmd, timeout=None):
    sha = head(repo_dir)
    dirty = bool(git(repo_dir, "status", "--porcelain", "--untracked-files=no").stdout.strip())
    t0 = now()
    try:
        r = subprocess.run(["nice", "-n", "19", "bash", "-c", cmd], cwd=repo_dir, capture_output=True, text=True, timeout=timeout)
        rc, log = r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:
        rc, log = 124, f"timeout after {timeout}s\n" + ((e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""))
    rec = dict(sha=sha, cmd=cmd, exit=rc, dirty=dirty, started=t0, finished=now(), log_tail=log[-4000:])
    if head(repo_dir) != sha:
        rec["exit"], rec["note"] = 125, "HEAD moved while the command ran"
    p = os.path.join(attest_dir(repo_dir), f"{sha}.json")
    runs = json.load(open(p)) if os.path.exists(p) else []
    runs.append(rec)
    json.dump(runs, open(p, "w"), indent=1)
    return rec


def attestations(repo_dir, sha):
    p = os.path.join(repo_dir, ".merge-kit", "attest", f"{sha}.json")
    return json.load(open(p)) if os.path.exists(p) else []


# ---------- stamps ----------

def stamp_path(repo, sha):
    d = os.path.join(state_dir(), "stamps", (repo or "unknown/unknown").replace("/", "__"))
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{sha}.json")


def write_stamp(repo, sha, info):
    json.dump(dict(repo=repo, sha=sha, at=now(), **info), open(stamp_path(repo, sha), "w"), indent=1)


def read_stamp(repo, sha):
    p = stamp_path(repo, sha)
    if not os.path.exists(p):
        return None
    s = json.load(open(p))
    return s if s.get("sha") == sha and s.get("repo") == repo else None


# ---------- override ----------

def override(action, repo, sha, detail=""):
    """Return True (and log) when MERGE_KIT_OVERRIDE carries a non-empty reason."""
    reason = (os.environ.get("MERGE_KIT_OVERRIDE") or "").strip()
    if not reason:
        return False
    log = os.environ.get("MERGE_KIT_OVERRIDE_LOG") or os.path.join(state_dir(), "overrides.log")
    os.makedirs(os.path.dirname(os.path.abspath(log)), exist_ok=True)
    line = json.dumps(dict(at=now(), action=action, repo=repo, sha=sha, reason=reason, detail=detail, cwd=os.getcwd()))
    with open(log, "a") as f:
        f.write(line + "\n")
    print(f"merge-kit gate: OVERRIDE used for {action} {repo}@{(sha or '')[:12]}: {reason!r} (logged to {log})", file=sys.stderr)
    return True


# ---------- where do pushes / PRs go ----------

def upstream_for(repo_dir, remote_url):
    """(kind, upstream) for a push to `remote_url` from `repo_dir`.

    kind: 'own' (our own project), 'third' (the branch is or will be a PR head against `upstream`),
    'local' (not GitHub and not declared), 'unknown' (GitHub but the fork parent could not be read).
    `git config merge-kit.upstream owner/name` declares the PR target explicitly (wins over the API)."""
    decl = git(repo_dir, "config", "--get", "merge-kit.upstream").stdout.strip()
    target = gh.owner_repo(remote_url)
    if decl:
        return ("own" if decl.split("/")[0] in gh.OWN else "third"), decl
    if not target:
        return "local", None
    owner = target.split("/")[0]
    if owner not in gh.OWN:
        return "third", target
    d = gh.api(f"repos/{target}")
    if isinstance(d, dict) and "fork" in d:
        if d.get("fork") and d.get("parent"):
            parent = d["parent"]["full_name"]
            return ("own" if parent.split("/")[0] in gh.OWN else "third"), parent
        return "own", target
    # offline: a sibling remote pointing at a non-own repo of the same name marks a fork
    name = target.split("/")[1].lower()
    for line in git(repo_dir, "remote", "-v").stdout.splitlines():
        o = gh.owner_repo(line.split()[1]) if len(line.split()) > 1 else None
        if o and o.split("/")[0] not in gh.OWN and o.split("/")[1].lower() == name:
            return "third", o
    return "unknown", target


def is_ancestor(repo_dir, a, b):
    return git(repo_dir, "merge-base", "--is-ancestor", a, b).returncode == 0


def pre_push(repo_dir, remote_name, remote_url, lines):
    """Decide a push. Returns (ok, messages). `lines` = pre-push stdin lines."""
    kind, up = upstream_for(repo_dir, remote_url)
    msgs = []
    if kind in ("own", "local"):
        return True, msgs
    if kind == "unknown":
        msgs.append(f"merge-kit gate: cannot tell whether {up} is a fork of a third-party repo (offline?); "
                    f"declare it with `git config merge-kit.upstream owner/name`")
    ok = True
    for line in lines:
        parts = line.split()
        if len(parts) != 4:
            continue
        lref, lsha, rref, rsha = parts
        if lsha == ZERO:
            msgs.append(f"merge-kit gate: REFUSED deleting {rref} on {remote_name}: branch deletion on a PR remote goes through the web UI")
            ok = ok and override("push-delete", up, rsha, rref)
            continue
        branch = rref.split("refs/heads/", 1)[-1]
        forced = rsha != ZERO and not is_ancestor(repo_dir, rsha, lsha)
        if forced:
            head_owner = (gh.owner_repo(remote_url) or "weiscadence/").split("/")[0]
            pr = gh.open_pr_for_branch(up, head_owner, branch) if up else None
            fb = gh.outside_feedback(up, pr) if pr else (set() if pr == {} else None)
            if fb is None or fb:
                why = (f"PR #{pr.get('number')} has reviews/comments by {len(fb)} other account(s)" if fb
                       else "could not read the PR's reviews (offline?)")
                msgs.append(f"merge-kit gate: REFUSED force-push of {lsha[:12]} over {rsha[:12]} to {remote_name}/{branch}: {why}. "
                            f"Add new commits on top instead (history-rewrite after review).")
                if override("force-push-after-review", up, lsha, branch):
                    msgs[-1] = msgs[-1].replace("REFUSED", "OVERRIDDEN (would refuse)", 1)
                else:
                    ok = False
                continue
        st = read_stamp(up, lsha)
        if st:
            msgs.append(f"merge-kit gate: ok {up}@{lsha[:12]} stamped {st['at']}")
            continue
        msgs.append(f"merge-kit gate: REFUSED push of {lsha[:12]} to {remote_name}/{branch}: no pass stamp for {up}@{lsha[:12]}.\n"
                    f"  Run: merge-kit gate {repo_dir} <base-ref> --repo {up}   (stamps HEAD only when no `ask` fired)\n"
                    f"  Loud bypass: MERGE_KIT_OVERRIDE='<reason>' git push ...  (logged)")
        if override("push", up, lsha, branch):
            msgs[-1] = msgs[-1].replace("REFUSED", "OVERRIDDEN (would refuse)", 1)
        else:
            ok = False
    return ok, msgs
