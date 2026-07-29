import pytest

from src.curl_importer import CurlImportError, extract_credentials


def test_extracts_cookie_and_csrf_token_from_browser_curl():
    curl = """curl 'https://sellercentral-japan.amazon.com/myinventory/gql' \\
      -H 'content-type: application/json' \\
      -H 'cookie: session=fake-value; other=fake' \\
      -H 'anti-csrftoken-a2z: fake-token'"""
    assert extract_credentials(curl) == ("session=fake-value; other=fake", "fake-token")


def test_extracts_cookie_from_curl_cookie_option():
    curl = "curl 'https://sellercentral-japan.amazon.com/myinventory/gql' -b 'session=fake-value' -H 'anti-csrftoken-a2z: fake-token'"
    assert extract_credentials(curl) == ("session=fake-value", "fake-token")


@pytest.mark.parametrize("curl", ["", "curl 'https://example.test' -H 'Cookie: x=1'", "not curl"])
def test_rejects_incomplete_or_invalid_curl(curl):
    with pytest.raises(CurlImportError):
        extract_credentials(curl)
