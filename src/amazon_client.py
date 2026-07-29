"""Amazon Seller Central 日本站 GraphQL 客户端。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests

from .session_service import SessionCredentials


GRAPHQL_URL = "https://sellercentral-japan.amazon.com/myinventory/gql"
USER_AGENT = "AmazonStockoutTool/0.1 (desktop)"
QUERY = """query getListingsV2($pagination: PaginationInput, $searchTerm: SearchTerm, $multiSelectFilters: [MultiSelectFilter], $sortRequest: SortRequest) {
  listingsV2(pagination: $pagination usecase: MANAGE_INVENTORY_VIEW searchTerm: $searchTerm multiSelectFilters: $multiSelectFilters sortRequest: $sortRequest features: [\"EML_CDQ_ENABLED\"]) {
    listings { coreListingFields { sku asin fulfillmentChannel } availability { quantity isQuantityInfinite inventoryAvailability availabilities { quantity fulfillmentChannelName isFulfilledByAmazon } } }
    count
  }
}"""


class AmazonClientError(Exception):
    """可安全显示给用户的客户端错误。"""


class SessionInvalidError(AmazonClientError):
    pass


class RateLimitedError(AmazonClientError):
    pass


class GraphQLError(AmazonClientError):
    pass


class NetworkError(AmazonClientError):
    pass


@dataclass
class AmazonClient:
    credentials: SessionCredentials
    http: requests.Session | Any = None
    timeout: float = 20.0

    def __post_init__(self) -> None:
        if self.http is None:
            self.http = requests.Session()

    @staticmethod
    def variables(term: str = "", size: int = 1) -> dict[str, Any]:
        return {
            "pagination": {"from": 0, "size": size},
            "sortRequest": {"key": "CREATE_DATE", "order": "DESCENDING"},
            "searchTerm": {"term": term, "fields": ["ALL"]},
            "multiSelectFilters": [
                {"key": "LISTING_STATUS", "values": ["All"]},
                {"key": "FULFILLMENT", "values": ["AllChannels"]},
                {"key": "CONDITION", "values": []},
            ],
        }

    def _post(self, term: str, size: int) -> dict[str, Any]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Origin": "https://sellercentral-japan.amazon.com",
            "Referer": "https://sellercentral-japan.amazon.com/myinventory/inventory",
            "User-Agent": USER_AGENT,
            **self.credentials.headers(),
        }
        try:
            response = self.http.post(
                GRAPHQL_URL, json={"query": QUERY, "variables": self.variables(term, size)},
                headers=headers, timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise NetworkError("Amazon 接口或网络连接异常") from exc
        if response.status_code in (401, 403):
            raise SessionInvalidError("Cookie 或 Anti-CSRF Token 已失效")
        if response.status_code == 429:
            raise RateLimitedError("请求过于频繁，请稍后重试")
        if response.status_code >= 400:
            raise AmazonClientError(f"Amazon 接口返回 HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise NetworkError("Amazon 返回了非 JSON 响应") from exc
        errors = payload.get("errors")
        if errors:
            message = str(errors[0].get("message", "GraphQL 请求失败")) if isinstance(errors[0], dict) else "GraphQL 请求失败"
            raise GraphQLError(f"GraphQL 请求失败：{message[:160]}")
        return payload

    def verify_session(self) -> None:
        self._post("", 1)

    def query_listings(self, term: str, size: int = 250) -> list[dict[str, Any]]:
        payload = self._post(term, size)
        result = payload.get("data", {}).get("listingsV2", {})
        listings = result.get("listings", [])
        return listings if isinstance(listings, list) else []
