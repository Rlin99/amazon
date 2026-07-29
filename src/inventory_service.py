"""库存响应解析与断货判断。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class InventoryRecord:
    sku: str
    asin: str
    fulfillment_channel: str
    quantity: int | float | None
    inventory_status: str
    is_out_of_stock: bool | None


def parse_listing(listing: dict[str, Any]) -> InventoryRecord | None:
    core = listing.get("coreListingFields") or {}
    availability = listing.get("availability") or {}
    sku = core.get("sku")
    if not isinstance(sku, str) or not sku.strip():
        return None
    quantity = availability.get("quantity")
    known_quantity = isinstance(quantity, (int, float)) and not isinstance(quantity, bool)
    is_infinite = availability.get("isQuantityInfinite") is True
    is_out = (False if is_infinite else quantity == 0) if known_quantity else None
    return InventoryRecord(
        sku=sku.strip(), asin=str(core.get("asin") or ""),
        fulfillment_channel=str(core.get("fulfillmentChannel") or ""),
        quantity=quantity if known_quantity else None,
        inventory_status=str(availability.get("inventoryAvailability") or ""),
        is_out_of_stock=is_out,
    )


def parse_listings(listings: list[dict[str, Any]]) -> list[InventoryRecord]:
    return [record for listing in listings if (record := parse_listing(listing)) is not None]

