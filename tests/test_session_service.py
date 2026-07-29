from src.session_service import SessionService


def test_credentials_are_memory_only_and_clearable():
    service = SessionService()
    assert service.set_credentials(" c ", " t ")
    assert service.credentials.headers() == {"Cookie": "c", "anti-csrftoken-a2z": "t"}
    service.clear()
    assert service.credentials is None

