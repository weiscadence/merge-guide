# merge-kit: pre-PR gate (deterministic, no paid API)

    merge-kit/merge-kit check <repo-dir> <base-ref> [--repo owner/name] [--body pr-body.md] [--title "feat: ..."]
    merge-kit/merge-kit selftest          # every check's fixture + every profile has sources
    merge-kit/merge-kit template TauCetiProject/TauCeti   # PR body skeleton
    merge-kit/try-pr owner/name PR-NUMBER [--index]       # run check on an existing GitHub PR (read-only)
    merge-kit/merge-kit attest <repo-dir> --cmd "pytest"  # run local CI on HEAD; record sha, exit code, log tail
    merge-kit/merge-kit gate <repo-dir> <base-ref> [--repo owner/name]   # check + required opt-in checks; stamp HEAD if no `ask`

`check` writes to `<repo-dir>/.merge-kit/` (override with `--out`):
- `REPORT.md`: findings grouped by the repo's rubric names, `ask` (a mechanical rule fired) vs
  `maybe` (heuristic, or a candidate list to review by hand), plus CI commands and the ready signal.
- `llm-pass-prompt.md`: rubric text + diff + the deterministic findings and reuse candidates. Hand it
  to a Claude subagent (subscription, free); merge-kit never calls a model.
- `findings.json`, `pr-body-template.md`.
Exit code 1 if any `ask` fired. Runs under `nice -n 19`; no builds (`--lake-lint` opts into `lake lint`,
`--mutation` into the `necessity` check, which runs the profile's test command once per non-test hunk).
`check` also runs the gate checks below; they need git and read the GitHub API through `gh` (`--offline`
turns the API ones into `maybe`). `validate/` runs only the original checks, so the measured numbers
are unchanged.

First run on a Lean repo builds a declaration index of `.lake/packages/mathlib` + the repo's
sources (TauCeti + Mathlib: 815k declarations, about 4 min, about 650 MB RAM, cached in `cache/` by git HEAD).

## Layout
- `repos/<owner>__<repo>.yaml`: one profile per repo (TauCeti, mathlib4, cslib, formal-conjectures, FLT,
  physlib, mpmath, abx, anchor, clean, rust-analyzer, tessera). Fields: `ai_policy`, `ci.local`, `pr` (title regex, body
  required/forbidden regexes, disclosure, template), `placement`, `review` (style, recurring asks
  with counts from our data), `max_open_prs`, `ready_signal`, `lean` (sorry/set_option/line rules).
  Gate fields: `ci.mutation_cmd` (+ `mutation_timeout`, `{tests}` = the diff's test files),
  `tests.paths`, `core_paths.globs`, `arbitrary_precision.value`.
  Every section has a `source:` (URL, repo file + line, or repo#PR); `selftest` fails a profile
  that lacks one.
- `checks/*.py`: one module per check, each with `run(ctx)` and `selftest()` on `checks/fixtures/`.
- `mergekit/`: Lean parsing (`lean.py`), index (`index.py`), git/ctx loading (`context.py`), CLI.
- `validate/`: evaluation on rubric-prereview v2's ground truth (see "Validation").

## Checks -> rubric names -> observatory taxonomy (kw-v1)
| check | what fires | rubric (TauCeti) | observatory class |
|---|---|---|---|
| reuse | same-shape / near-name decls in local Mathlib + repo, with file:line; long `have`s | reuse | reuse |
| placement P1-P3 | prefix-sharing sibling files; redundant import (transitive); `import Mathlib` | placement | placement |
| placement P4 | nearest neighbours by name live in another file of the same area (heuristic) | placement | placement |
| placement P5 | `private` theorem about library notions only (heuristic) | api-design + placement | api-design, placement |
| naming | UpperCamel theorems, snake structures/defs, `_iff` without `↔`, `coe`→`coeFn`, receiver namespace, `lemma` keyword | naming | naming |
| docs | module docstring, public def docstrings, roadmap/proof-mechanics wording | documentation | docs |
| generality | `0 < t` vs `t ≠ 0`, Field/RCLike unused, fixed ℚ base field, unused named hyps (all heuristic) | generality | generality |
| attribution | PR body regexes (`Roadmap:`, Quality pass Q1-Q5, disclosure), title regex, `Authors:` header | attribution, quality-pass, policy | attribution, docs (Q-blocks), policy |
| scope | allowed paths, size caps, topic spread, whitespace-only hunks | scope | scope |
| hygiene | sorry/admit, set_option, native_decide, debug commands, line length | (CI) | ci |
| proof-shape | proof > 50 lines, ≥6-step `rw`, undocumented `show` | proof-quality | proof-quality |

Gate checks (added after the reviews of mpmath#1241, gap#6905 and ArkLib#1617; none is measured on the
validation split yet):
| check | what fires | severity |
|---|---|---|
| necessity | a non-test hunk reverted alone and `ci.mutation_cmd` still passes (opt-in: `--mutation`, required by `gate` when the profile defines the command) | ask |
| provenance | new expected values in tests with >= 12 significant digits and no comment on how they were computed | ask |
| core_surface | the diff touches `core_paths` and the account has no merged PR in the repo (unknown: maybe) | ask |
| rewrite | an open PR for the branch has outside reviews/comments and HEAD does not extend its remote head | ask |
| ci_head | no green `attest` record for HEAD (a record from a dirty tree does not count) | ask |
| machine_const | `53`, `1e308`, `2**62`... in non-test code of an `arbitrary_precision` profile | maybe |
| lean_api | docstring says "inverse"/"bijection"/... with no lemma named for it; new def without `_apply`; name stem already used elsewhere in the repo | maybe |
Not mechanised: "rename into the target namespace's vocabulary" and "general helper stated for a special
size" (ArkLib#1617) need judgement, and a rule for them would mostly fire on correct code.
Not covered by any check: observatory `correctness`, `root-cause` (no deterministic signal;
leave to the LLM pass and to the human).

## Enforcing the gate
`gate` writes a pass stamp keyed by (upstream repo, HEAD sha) under `$MERGE_KIT_STATE` when no `ask`
fired and no required check was skipped. A new commit has no stamp. Three entry points read it:
- `merge-kit hook-pre-push <remote> <url>`: body for a git `pre-push` hook (for example a global
  `core.hooksPath` directory whose `pre-push` first runs the repo's own hook). A push to a remote that is,
  or is a fork of, a repo outside our own accounts needs a stamp for each pushed sha. A force-push over a
  branch whose open PR has outside reviews or comments is refused even when stamped. Pushes to our own
  repos and to non-GitHub remotes pass. `git config merge-kit.upstream owner/name` declares the PR target
  when the API cannot tell.
- `merge-kit guard-gh <gh args>`: for a `gh` wrapper placed before the real `gh` in `PATH`; refuses
  `gh pr create` and `gh pr ready` against a third-party repo without a stamp for the head commit.
- `merge-kit verify --repo owner/name --sha SHA`: for scripts that open PRs through the REST API.
The only bypass is `MERGE_KIT_OVERRIDE="<reason>"`, which lets one action through and appends sha,
repo and reason to `$MERGE_KIT_OVERRIDE_LOG`.

## Validation (honest numbers: see validate/RESULTS.md)
Same ground truth and split as rubric-prereview v2 (first-round bot asks from original comment
versions; test = sha256 split). **Contamination warning:** the test asks were read before the
checks were written (the brief points at v2's report), and four fixtures mirror test asks
(1202, 8954, 19002, 44204). Test recall is therefore optimistic. The dev split's ask texts were
not read while writing the rules, only review-lessons' summaries; dev is the more honest number.

## What it does not catch
api-design asks for missing lemmas (`piHilbertBasis_apply`), correctness, proof-plan reuse that
needs semantic matching (a `have` restating an existing lemma under different notation), the
"is this hypothesis needed" judgement, and anything that needs the roadmap. A clean report does
not clear the PR.
