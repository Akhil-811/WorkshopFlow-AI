import pytest
from app.security import hash_password, verify_password

def test_password_hashing_and_minimum_length():
    with pytest.raises(ValueError): hash_password("short")
    encoded = hash_password("Correct-Horse-Battery-7")
    assert verify_password("Correct-Horse-Battery-7", encoded)
    assert not verify_password("wrong-password", encoded)
