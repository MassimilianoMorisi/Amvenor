from app.core.security import (
    generate_csrf_token,
    generate_session_token,
    hash_password,
    hash_session_token,
    verify_csrf_token,
    verify_password,
)


def test_argon2id_password_hashing_and_verification() -> None:
    raw_password: str = "correct-horse-battery-staple"
    hashed: str = hash_password(raw_password)

    assert hashed.startswith("$argon2id$")
    assert raw_password not in hashed
    assert verify_password(raw_password, hashed) is True
    assert verify_password("wrong-password-value", hashed) is False
    assert verify_password(raw_password, "not-a-valid-hash") is False


def test_session_and_csrf_token_primitives() -> None:
    raw_token_a: str = generate_session_token()
    raw_token_b: str = generate_session_token()
    hashed_a: str = hash_session_token(raw_token_a)

    assert raw_token_a != raw_token_b
    assert len(hashed_a) == 64
    assert hashed_a == hash_session_token(raw_token_a)
    assert raw_token_a not in hashed_a

    csrf_token: str = generate_csrf_token()
    assert len(csrf_token) == 64
    assert verify_csrf_token(csrf_token, csrf_token) is True
    assert verify_csrf_token("wrong-token", csrf_token) is False
    assert verify_csrf_token(None, csrf_token) is False
    assert verify_csrf_token("", csrf_token) is False
