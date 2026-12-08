from task_tracker.web_auth import verify_password


def test_password_check_accepts_only_matching_non_empty_values() -> None:
    assert verify_password("secret-value", "secret-value") is True
    assert verify_password("wrong", "secret-value") is False
    assert verify_password("", "secret-value") is False
    assert verify_password("secret-value", "") is False
