import pytest

from forge.auth import throttle
from forge.auth.passwords import (
    WeakPasswordError,
    hash_password,
    needs_rehash,
    verify_password,
)


def test_hash_is_argon2id_and_verifies() -> None:
    h = hash_password("a very long passphrase")
    assert h.startswith("$argon2id$")
    assert verify_password(h, "a very long passphrase")
    assert not verify_password(h, "wrong passphrase!!")
    assert not needs_rehash(h)


def test_unknown_user_never_verifies() -> None:
    assert not verify_password(None, "forge-dummy-password-for-timing")


@pytest.mark.parametrize("pw", ["short", "x" * 129])
def test_policy_rejects(pw: str) -> None:
    with pytest.raises(WeakPasswordError):
        hash_password(pw)


def test_overlong_password_is_rejected_without_hashing() -> None:
    assert not verify_password(hash_password("a very long passphrase"), "x" * 500)


def test_lockout_grows_and_is_capped(make_settings) -> None:  # type: ignore[no-untyped-def]
    s = make_settings(login_max_failures=5, login_max_lockout_seconds=900)
    assert [throttle.lockout_seconds(n, s) for n in (4, 5, 6, 7, 20)] == [0, 30, 60, 120, 900]
    assert throttle.email_key("  Alice@Example.COM ") == "alice@example.com"
