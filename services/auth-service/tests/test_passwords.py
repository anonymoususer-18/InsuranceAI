from app.passwords import hash_password, verify_password


def test_hash_roundtrip():
    encoded = hash_password("S3cret!pw", 1000)
    assert encoded.startswith("pbkdf2_sha256$1000$")
    assert verify_password("S3cret!pw", encoded)
    assert not verify_password("wrong", encoded)


def test_same_password_gets_unique_salt():
    first = hash_password("S3cret!pw", 1000)
    second = hash_password("S3cret!pw", 1000)
    assert first != second  # random salt per hash
    assert verify_password("S3cret!pw", first)
    assert verify_password("S3cret!pw", second)


def test_malformed_hash_is_rejected_not_crashing():
    assert not verify_password("x", "garbage")
    assert not verify_password("x", "md5$1$00$00")
