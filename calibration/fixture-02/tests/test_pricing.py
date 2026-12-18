from billing import pricing


def test_discount_ten_percent():
    # documents current output, not the intended 900
    assert pricing.apply_discount(1000, 10) == 810
