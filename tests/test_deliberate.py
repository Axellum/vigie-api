def test_a_deliberate_failure() -> None:
    raise AssertionError("on purpose, removed before the merge")
