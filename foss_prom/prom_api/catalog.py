"""Stock and price push payloads for `/products/edit`, and the catalog rows of a Prom import, as plain data.

This module never imports Frappe.
"""

from foss_prom.prom_api.client import PAGE

CURRENCY = "UAH"  # the currency of Prom orders


def is_prom_id(value):
	return value.isascii() and value.isdigit()


def available_qty(actual, reserved):
	"""What can be sold: the stock in the store warehouse minus what open orders reserve, never below zero."""
	return max(0.0, float(actual or 0) - float(reserved or 0))


def is_available(qty, is_stock_item):
	return (not is_stock_item) or qty > 0


def push_item(prom_id, qty, is_stock_item, price=None, wholesale=None, mark_in_stock=False):
	"""One `/products/edit` row. `price` is left out when the Item has no price (Prom would refuse 0); `wholesale` is
	the list of `(minimum quantity, rate)` when wholesale prices are sent (an empty list clears the grid on Prom)."""
	available = is_available(qty, is_stock_item)
	row = {"id": int(prom_id), "presence": "available" if available else "not_available"}
	if is_stock_item:
		row["quantity_in_stock"] = int(qty)
	if price:
		row["price"] = float(price)
	if wholesale is not None:
		row["prices"] = [
			{"price": float(rate), "minimum_order_quantity": float(min_qty)}
			for min_qty, rate in sorted(wholesale)
		]
	if mark_in_stock:
		row["in_stock"] = available
	return row


def batches(rows, size=PAGE):
	rows = list(rows)
	for start in range(0, len(rows), size):
		yield rows[start : start + size]


def push_errors(answer):
	"""The `errors` of an edit answer as `["<id>: <text>", ...]`; Prom documents it only as an object."""
	errors = (answer or {}).get("errors") or {}
	if isinstance(errors, list):
		return [str(error) for error in errors]
	result = []
	for key, value in errors.items():
		text = "; ".join(str(v) for v in value) if isinstance(value, list) else str(value)
		result.append(f"{key}: {text}")
	return result


def localized(value, fallback, language):
	"""A `*_multilang` value in `language`, else the plain one."""
	return ((value or {}).get(language) or fallback or "").strip()


def group_rows(groups, language):
	"""Prom groups as `{id, name, parent}`, parents before children, with `is_group` for a group that has children."""
	rows = {
		str(g["id"]): {
			"id": str(g["id"]),
			"name": localized(g.get("name_multilang"), g.get("name"), language) or str(g["id"]),
			"parent": str(g["parent_group_id"]) if g.get("parent_group_id") else "",
		}
		for g in groups
	}
	parents = {row["parent"] for row in rows.values()}
	ordered, placed = [], set()
	while len(ordered) < len(rows):
		ready = [
			row
			for key, row in rows.items()
			if key not in placed
			and (not row["parent"] or row["parent"] in placed or row["parent"] not in rows)
		]
		if not ready:  # a cycle in the answer: put the rest under the root
			ready = [dict(row, parent="") for key, row in rows.items() if key not in placed]
		for row in ready:
			placed.add(row["id"])
			ordered.append(dict(row, is_group=1 if row["id"] in parents else 0))
	return ordered


def product_row(product, language):
	"""What the import needs of one Prom product."""
	group = product.get("group") or {}
	return {
		"prom_product_id": str(product["id"]),
		"external_id": (product.get("external_id") or "").strip(),
		"sku": (product.get("sku") or "").strip(),
		"name": localized(product.get("name_multilang"), product.get("name"), language),
		"description": localized(product.get("description_multilang"), "", language),
		"group_id": str(group["id"]) if group.get("id") else "",
		"uom": (product.get("measure_unit") or "").strip().rstrip("."),
		"is_stock_item": 0 if product.get("selling_type") == "service" else 1,
		"price": product.get("price"),
		"currency": product.get("currency") or CURRENCY,
		"wholesale": [
			(float(p["minimum_order_quantity"]), float(p["price"]))
			for p in product.get("prices") or []
			if p.get("minimum_order_quantity") and p.get("price")
		],
		"quantity": product.get("quantity_in_stock"),
	}
