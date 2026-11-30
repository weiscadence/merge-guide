"""machine_const: machine-float constants in an arbitrary-precision library (mpmath#1241).

  M1 profile `arbitrary_precision.value: true`; an added non-test, non-comment line has a bare
     machine constant: 53 (double mantissa bits), 52/1023/1024/1074, 1e308 / 1.8e308 / 2.2e-308 /
     2.2e-16 / 5e-324, 2**52/53/62/63/64, 1<<53, 0x7ff... -> maybe. In a multiprecision library a
     machine-float shortcut needs a full-precision fallback, and such constants come from
     `sys.float_info` (or the library's own precision), not a literal.
"""
import re
from mergekit.context import finding, is_test

NAME = "machine_const"
RUBRIC = "correctness"
CODE_EXT = (".py", ".pyx", ".c", ".h", ".cc", ".cpp", ".rs", ".jl", ".g", ".gi", ".gd")
PAT = re.compile(r"(?<![\w.])(53|52|1023|1024|1074)(?![\w.])|(?<![\w.])(1(\.\d+)?e\+?308|2\.22\d*e-(308|16)|5e-324|4\.9\d*e-324)(?![\w])"
                 r"|\b2\s*\*\*\s*(52|53|62|63|64)\b|\b1\s*<<\s*(52|53|62|63|64)\b|\b0x7ff[0-9a-f]*\b", re.I)


def run(ctx):
    if not (ctx.profile.get("arbitrary_precision") or {}).get("value"):
        return []
    out = []
    for f in ctx.files:
        if f.status == "removed" or is_test(f.name, ctx.profile) or not f.name.endswith(CODE_EXT):
            continue
        for ln in sorted(f.added):
            if ln - 1 >= len(f.lines):
                continue
            raw = f.lines[ln - 1]
            code = re.sub(r"(#|//).*$", "", raw)
            code = re.sub(r"(['\"]).*?\1", "''", code)
            m = PAT.search(code)
            if m:
                out.append(finding(NAME, RUBRIC, f.name, ln, f"machine constant `{m.group(0)}` in an arbitrary-precision library: "
                                   "derive it (sys.float_info, the working precision) and keep a full-precision path", "maybe",
                                   heuristic=True, evidence=[raw.strip()[:120]]))
    return out


def selftest():
    from mergekit.context import Context, File
    src = "x = 53\nif prec <= 53:  # ok as comment 53\n    pass\ny = 2**62\nz = abs(v) < 1e308\nn = 530\ns = 'a53'\n"
    fs = run(Context("t/t", {"arbitrary_precision": {"value": True}}, [File("mpmath/libmp/x.py", "added", "", src),
                                                                        File("mpmath/tests/test_x.py", "added", "", src)]))
    assert sorted(x["line"] for x in fs) == [1, 2, 4, 5], fs
    assert run(Context("t/t", {}, [File("a.py", "added", "", src)])) == []
    return "ok"
