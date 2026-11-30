"""lean_api: API-shape rules from ArkLib#1617, the mechanical subset (all `maybe`).

  L1 a new declaration's docstring claims a property ("inverse", "bijection", "injective",
     "surjective", "monotone", "involution") and no new declaration in the diff is named for it
     (`*_inv*`, `leftInverse`, `*_bijective`, `*Equiv*`, `*_injective`, `monotone_*`, `*_involutive`, ...)
     -> maybe: each docstring claim needs a matching lemma (one direction proved is not "inverse").
  L2 a new public `def` that returns a function or has explicit arguments and no new `<name>_apply`,
     `<name>_def`, `<name>_eq` or `<name>_*` lemma in the diff -> maybe: callers will have to unfold it.
  L3 a new name's camelCase/snake stem (>= 6 letters, not a common word) already names something in
     other files of the repo -> maybe, with up to 3 files: check the stem means the same thing there.
  Not mechanised (mostly noise): "rename to the target namespace's vocabulary" (needs taste) and
  "a general helper stated for a special size" (generality.py covers the cheap part).
"""
import re, subprocess
from mergekit import lean
from mergekit.context import finding

NAME = "lean_api"
RUBRIC = "api-design"
CLAIMS = {
    "inverse": r"inv|leftInverse|rightInverse|left_inverse|right_inverse|symm|_comp_|Equiv|equiv",
    "bijection": r"bijective|Bijective|Equiv|equiv|bij",
    "bijective": r"bijective|Bijective|Equiv|equiv",
    "injective": r"injective|Injective|inj",
    "surjective": r"surjective|Surjective|surj",
    "monotone": r"mono|Monotone|strictMono|StrictMono",
    "involution": r"involutive|Involutive|_self|_twice",
}
COMMON = set("""theorem lemma function element elements proof value values number numbers length vector
matrix finite index indices basis module domain sum product equal equals general simple""".split())


def stems(name):
    last = name.split(".")[-1]
    return [w for w in re.findall(r"[A-Z]?[a-z]+", last) if len(w) >= 6 and w.lower() not in COMMON]


def run(ctx):
    out = []
    lean_files = ctx.lean_files()
    new = [d for f in lean_files for d in f.new_decls()]
    new_names = [d["name"].split(".")[-1] for d in new]
    for f in lean_files:
        for d in f.new_decls():
            if d["doc"]:
                start = max(0, d["line"] - 12)
                doc = " ".join(f.lines[start:d["line"] - 1])
                doc = doc[doc.rfind("/--"):] if "/--" in doc else ""
                for word, rx in CLAIMS.items():
                    if re.search(r"\b" + word, doc, re.I) and not any(re.search(rx, n) for n in new_names if n != d["name"].split(".")[-1]):
                        out.append(finding(NAME, RUBRIC, f.name, d["line"], f"docstring of `{d['name']}` says \"{word}\" but no new lemma is named for it",
                                           "maybe", decl=d["full"], heuristic=True))
                        break
            if d["kind"] == "def" and not d["private"] and d["name"]:
                base = d["name"].split(".")[-1]
                has_args = bool(re.search(r"^\s*\(", d["sig"]))
                returns_fn = "→" in lean.conclusion(d["sig"])
                if (has_args or returns_fn) and not any(n.startswith(base + "_") for n in new_names):
                    out.append(finding(NAME, RUBRIC, f.name, d["line"], f"new def `{d['name']}` has no `{base}_apply`/`{base}_def` lemma in the diff",
                                       "maybe", decl=d["full"], heuristic=True))
    if ctx.repo_dir:
        changed = {f.name for f in lean_files}
        seen = set()
        for d in new:
            for s in stems(d["name"]):
                if s.lower() in seen:
                    continue
                seen.add(s.lower())
                r = subprocess.run(["git", "-C", ctx.repo_dir, "grep", "-l", "-i", "-w", "-E", rf"\w*{s}\w*", ctx.tree_ref or "HEAD", "--", "*.lean"],
                                   capture_output=True, text=True)
                files = [p.split(":", 1)[-1] for p in r.stdout.split()]
                files = [p for p in files if p not in changed][:3]
                if files:
                    out.append(finding(NAME, "naming", "", 0, f"name stem `{s}` (from `{d['name']}`) is already used in {', '.join(files)}: same meaning?",
                                       "maybe", decl=d["full"], heuristic=True))
    return out


def selftest():
    from mergekit.context import Context, File
    src = open(__file__.replace("lean_api.py", "fixtures/lean_api.lean")).read()
    fs = run(Context("t/t", {}, [File("T/L.lean", "added", "", src)]))
    msgs = " | ".join(x["msg"] for x in fs)
    assert "`evens` has no" in msgs and "says \"inverse\"" in msgs, msgs
    assert "`odds` has no" not in msgs and "`interleave` has no" not in msgs, msgs   # odds_apply, interleave_def exist
    return "ok"
