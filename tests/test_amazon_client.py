import pytest

from src.amazon_client import AmazonClient, SessionInvalidError
from src.session_service import SessionCredentials


class Response:
    def __init__(self, status=200, payload=None): self.status_code, self.payload = status, payload or {"data": {"listingsV2": {"listings": []}}}
    def json(self): return self.payload


class Http:
    def __init__(self, response): self.response = response; self.calls = []
    def post(self, *args, **kwargs): self.calls.append((args, kwargs)); return self.response


def test_request_uses_minimal_contract_and_parses_listings():
    listing = {"coreListingFields": {"sku": "A"}, "availability": {"quantity": 0}}
    http = Http(Response(payload={"data": {"listingsV2": {"listings": [listing]}}}))
    client = AmazonClient(SessionCredentials("cookie", "token"), http=http)
    assert client.query_listings("abc") == [listing]
    body = http.calls[0][1]["json"]
    assert body["variables"]["searchTerm"]["term"] == "abc"
    assert "Cookie" in http.calls[0][1]["headers"]


def test_401_is_session_error_without_exposing_credentials():
    client = AmazonClient(SessionCredentials("secret-cookie", "secret-token"), http=Http(Response(401)))
    with pytest.raises(SessionInvalidError, match="失效") as error:
        client.verify_session()
    assert "secret" not in str(error.value)

