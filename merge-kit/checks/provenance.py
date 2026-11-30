"""provenance: a new expected value in a test says how it was computed (mpmath#1241).

  R1 an added line in a test file carries a long numeric literal (>= `tests.provenance_digits`
     significant digits, default 12) or a quoted high-precision value (`mpf('...')`, `mpc('...')`,
     `Decimal('...')`, `"1.2345678901234"`), or is an `assert_almost_equal` / `approx` / `assertAlmostEqual`
     comparison against one, and no comment on that line or within the 3 lines above says where it
     came from -> ask. One finding per contiguous block of such lines.
     A comment naming the method (computed / reference / digits / series ...) earlier in the same
     top-level block of added lines covers that block; one that says "following" or "below" covers
     the rest of the run of added lines (one note above a group of new tests).
  The comment should name a method independent of the code under test, run on the exact test inputs.
"""
import re
from mergekit.context import finding, is_test

NAME = "provenance"
RUBRIC = "tests"
NUM = re.compile(r"(?<![\w.])[-+]?(\d[\d_]*\.?[\d_]*(?:[eE][-+]?\d+)?)")
QUOTED = re.compile(r"""\b(?:mpf|mpc|mpmathify|Decimal|Fraction|BigFloat|big)\(\s*['"]([-+]?[\d.]+(?:[eE][-+]?\d+)?)['"]""")
PROV = re.compile(r"comput|calculat|obtain|reference|derived|digits|wolfram|mathematica|sage|maple|oeis|arb|flint|series|quadrature|independent", re.I)
COMMENT = re.compile(r"(^|\s)(#|//|--|/\*|\(\*)")


def sig_digits(lit):
    mant = re.split(r"[eE]", lit.replace("_", ""))[0].replace(".", "").lstrip("+-").lstrip("0")
    return len(mant)


def long_value(line, k):
    code = line.split("#")[0] if "#" in line else line
    if any(sig_digits(m.group(1)) >= k for m in QUOTED.finditer(code)):
        return True
    for m in re.finditer(r"""['"]([-+]?\d[\d.]*(?:[eE][-+]?\d+)?)['"]""", code):
        if sig_digits(m.group(1)) >= k and "." in m.group(1):
            return True
    return any(sig_digits(m.group(1)) >= k and ("." in m.group(1) or "e" in m.group(1).lower()) for m in NUM.finditer(code))


def run(ctx):
    out = []
    k = int(((ctx.profile.get("tests") or {}).get("provenance_digits")) or 12)
    for f in ctx.files:
        if f.status == "removed" or not is_test(f.name, ctx.profile):
            continue
        hits = [ln for ln in sorted(f.added) if ln - 1 < len(f.lines) and long_value(f.lines[ln - 1], k)]
        blocks, prev = [], None
        for ln in hits:
            if prev is not None and ln - prev <= 2:
                blocks[-1].append(ln)
            else:
                blocks.append([ln])
            prev = ln
        for b in blocks:
            window = f.lines[max(0, b[0] - 4):b[-1]]
            if any(COMMENT.search(l) for l in window):
                continue
            # a provenance comment earlier in the same run of added lines covers the whole run
            # (a note that says "following"/"below" reaches past the enclosing top-level block)
            k0, top = b[0], None
            while k0 - 1 in f.added:
                k0 -= 1
                if top is None and re.match(r"\S", f.lines[k0 - 1]) and not COMMENT.match(f.lines[k0 - 1]):
                    top = k0
            run_lines = f.lines[k0 - 1:b[0] - 1]
            block = f.lines[(top or k0) - 1:b[0] - 1]
            if any(COMMENT.search(l) and PROV.search(l) and re.search(r"follow|below", l, re.I) for l in run_lines) \
                    or any(COMMENT.search(l) and PROV.search(l) for l in block):
                continue
            out.append(finding(NAME, RUBRIC, f.name, b[0],
                               f"{len(b)} new expected value(s) with >= {k} significant digits and no comment saying how they were computed",
                               "ask", evidence=[f.lines[b[0] - 1].strip()[:120]]))
    return out


def selftest():
    from mergekit.context import Context, File
    src = open(__file__.replace("provenance.py", "fixtures/provenance_test.py")).read()
    fs = run(Context("t/t", {}, [File("mpmath/tests/test_x.py", "added", "", src), File("mpmath/x.py", "added", "", src)]))
    lines = sorted(x["line"] for x in fs)
    assert all(x["file"].endswith("test_x.py") for x in fs), fs          # only test files
    assert lines == [3, 12], fs   # bare float block, then mpf string; the commented ones and short ones pass
    return "ok"
