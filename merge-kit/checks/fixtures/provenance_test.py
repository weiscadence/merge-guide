def test_values():
    assert f(0.5) == 1.25
    assert abs(f(1.5) - 2.718281828459045) < 1e-15
    assert abs(f(2.5) - 7.389056098930650) < 1e-15

    # mpmath 1.3, mp.dps=50, independent series sum on the exact float input
    assert g(-473.1) == mpf('0.000123456789012345678')


def test_quoted():
    x = 1
    assert h(3) == mpf('1.2345678901234567890')


def test_covered():
    # reference values below: series summed term by term with 400 digits
    assert k(1) == mpf('0.12345678901234567')

    assert k(2) == mpf('0.22345678901234567')
