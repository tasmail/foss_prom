"""The product feed Prom pulls by link: the only guest method of the app. It reads, never writes.

`/api/method/foss_prom.feed.products?store=<store>&key=<feed key>`. An unknown store, a disabled store and a wrong key
get the same bare 403; a failure gets a bare 500. Nothing of the request (and never the key) goes into the Error Log.
"""

import hmac
import traceback

import frappe
from frappe.rate_limiter import rate_limit
from frappe.utils import get_url, now_datetime, nowdate
from werkzeug.wrappers import Response

from foss_prom import stock
from foss_prom.prom_api import feed as yml
from foss_prom.prom_api.catalog import CURRENCY as BASE_CURRENCY

XML = "application/xml; charset=utf-8"


class FeedError(Exception):
	"""A setting the feed cannot be built without; its text goes into the Error Log of the store."""


def authorised(store, key):
	"""The enabled store whose feed key equals `key` (compared in constant time), else None."""
	if not (isinstance(store, str) and isinstance(key, str) and store and key):
		return None
	if not frappe.db.exists("Prom Store", store):
		return None
	doc = frappe.get_doc("Prom Store", store)
	stored = doc.get_password("feed_key", raise_exception=False) or ""
	if not (doc.enabled and stored and hmac.compare_digest(stored.encode(), key.encode())):
		return None
	return doc


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=60, seconds=60 * 60)
def products(store=None, key=None):
	try:
		doc = authorised(store, key)
	except Exception:  # noqa: BLE001 - a guest gets a bare 500, never a traceback
		return Response(status=500)
	if not doc:
		return Response("Forbidden", status=403, content_type="text/plain; charset=utf-8")
	try:
		return Response(build(doc), status=200, content_type=XML)
	except FeedError as error:
		text = str(error)
	except Exception:  # noqa: BLE001 - logged for the store, the guest gets a bare 500
		text = traceback.format_exc()  # code lines and the exception, no local values
	frappe.form_dict.clear()  # the Error Log keeps the request arguments otherwise
	frappe.log_error(
		title=f"Prom {doc.name}: feed", message=text, reference_doctype="Prom Store", reference_name=doc.name
	)
	return Response(status=500)


def currency_rate(currency):
	"""Rate 1 for UAH, else the latest stored selling Currency Exchange to UAH (no external lookup for a guest)."""
	if currency == BASE_CURRENCY:
		return 1
	rows = frappe.get_all(
		"Currency Exchange",
		filters={
			"from_currency": currency,
			"to_currency": BASE_CURRENCY,
			"for_selling": 1,
			"date": ("<=", nowdate()),
		},
		fields=["exchange_rate"],
		order_by="date desc",
		limit=1,
	)
	if not rows or not rows[0].exchange_rate:
		raise FeedError(
			f"There is no Currency Exchange from {currency} to {BASE_CURRENCY} for selling: add one, or use a "
			f"price list in {BASE_CURRENCY}."
		)
	return rows[0].exchange_rate


def picture(image):
	"""The absolute address of a public image; a private file is left out."""
	if not image or image.startswith("/private/"):
		return None
	return image if image.startswith(("http://", "https://")) else get_url(image)


def categories(group_names):
	"""The item groups and every parent of them up to (without) the root of the tree."""
	result, seen, todo = [], set(), list(group_names)
	while todo:
		name = todo.pop()
		if not name or name in seen:
			continue
		seen.add(name)
		parent = frappe.db.get_value("Item Group", name, "parent_item_group")
		if not parent:
			continue  # the root
		root = not frappe.db.get_value("Item Group", parent, "parent_item_group")
		result.append({"id": name, "name": name, "parent": "" if root else parent})
		todo.append(parent)
	return sorted(result, key=lambda row: row["id"])


def build(store):
	currency = frappe.db.get_value("Price List", store.price_list, "currency")
	rate = currency_rate(currency)
	codes = frappe.get_all(
		"Prom Item", filters={"prom_store": store.name, "in_feed": 1}, pluck="item_code", order_by="item_code"
	)
	items = frappe.get_all(
		"Item",
		filters={"name": ("in", codes or [""]), "disabled": 0, "has_variants": 0},
		fields=[
			"name",
			"item_name",
			"item_group",
			"variant_of",
			"is_stock_item",
			"image",
			"description",
			"prom_description",
			"_user_tags",
		],
		order_by="name",
	)
	names = [item.name for item in items]
	qty = stock.quantities(names, store.warehouse)
	rates = stock.prices(names, store.price_list)
	grids = stock.wholesale(names, store.price_list, store.company) if store.push_wholesale else {}
	params = {}
	for row in frappe.get_all(
		"Item Variant Attribute",
		filters={"parent": ("in", names or [""]), "parenttype": "Item"},
		fields=["parent", "attribute", "attribute_value"],
		order_by="idx",
	):
		if row.attribute_value:
			params.setdefault(row.parent, []).append((row.attribute, row.attribute_value))
	offers = []
	for item in items:
		quantity = qty.get(item.name, 0)
		offers.append(
			{
				"id": item.name,
				"name": item.item_name or item.name,
				"price": rates.get(item.name),
				"wholesale": grids.get(item.name),
				"category": item.item_group,
				"group_id": item.variant_of,
				"is_stock_item": item.is_stock_item,
				"available": bool(quantity > 0 or not item.is_stock_item),
				"quantity": quantity if item.is_stock_item else None,
				"picture": picture(item.image),
				"description": (item.prom_description or item.description)
				if store.feed_descriptions
				else None,
				"keywords": [tag for tag in (item._user_tags or "").split(",") if tag.strip()],
				"params": params.get(item.name, []) if item.variant_of else [],
			}
		)
	return yml.build(
		now_datetime().strftime("%Y-%m-%d %H:%M"),
		currency,
		rate,
		categories({item.item_group for item in items}),
		offers,
	)
