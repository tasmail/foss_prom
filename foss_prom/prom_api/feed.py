"""The YML product feed Prom pulls by link, built from plain dicts with ElementTree.

This module never imports Frappe. Every text is written as ordinary escaped XML text (descriptions too, instead of a
hand-made CDATA section): any XML parser reads back exactly the same characters, and item texts cannot break out of
their element.
"""

import xml.etree.ElementTree as ET


def _text(parent, tag, value, **attributes):
	element = ET.SubElement(parent, tag, {k: str(v) for k, v in attributes.items()})
	element.text = str(value)
	return element


def _number(value):
	return f"{float(value):.2f}"


def selling_type(offer):
	"""`u` (retail and wholesale) with a wholesale grid, `s` for a service, else `r` (retail)."""
	if offer.get("wholesale"):
		return "u"
	return "r" if offer.get("is_stock_item", 1) else "s"


def build(date, currency, rate, categories, offers):
	"""The feed as UTF-8 bytes.

	`categories`: `[{"id", "name", "parent"}]`; `offers`: dicts with `id`, `name`, `price`, `category`, and optionally
	`group_id`, `wholesale` (`[(minimum quantity, rate)]`), `description`, `picture`, `quantity` (stock items only),
	`is_stock_item`, `available`, `keywords`, `params` (`[(attribute, value)]`).
	"""
	root = ET.Element("yml_catalog", date=date)
	shop = ET.SubElement(root, "shop")
	currencies = ET.SubElement(shop, "currencies")
	ET.SubElement(currencies, "currency", id=currency, rate=str(rate))
	section = ET.SubElement(shop, "categories")
	for category in categories:
		attributes = {"id": category["id"]}
		if category.get("parent"):
			attributes["parentId"] = category["parent"]
		_text(section, "category", category["name"], **attributes)
	section = ET.SubElement(shop, "offers")
	for offer in offers:
		attributes = {
			"id": offer["id"],
			"available": "true" if offer.get("available", True) else "false",
			"selling_type": selling_type(offer),
		}
		if offer.get("group_id"):
			attributes["group_id"] = offer["group_id"]
		element = ET.SubElement(section, "offer", attributes)
		_text(element, "name", offer["name"])
		_text(element, "name_ua", offer["name"])
		if offer.get("price"):
			_text(element, "price", _number(offer["price"]))
		if offer.get("wholesale"):
			prices = ET.SubElement(element, "prices")
			for min_qty, value in sorted(offer["wholesale"]):
				price = ET.SubElement(prices, "price")
				_text(price, "value", _number(value))
				_text(price, "quantity", f"{float(min_qty):g}")
		_text(element, "currencyId", currency)
		if offer.get("category"):
			_text(element, "categoryId", offer["category"])
		if offer.get("picture"):
			_text(element, "picture", offer["picture"])
		_text(element, "vendorCode", offer["id"])
		if offer.get("description"):
			_text(element, "description", offer["description"])
			_text(element, "description_ua", offer["description"])
		if offer.get("is_stock_item", 1) and offer.get("quantity") is not None:
			_text(element, "quantity_in_stock", int(offer["quantity"]))
		if offer.get("keywords"):
			_text(element, "keywords_ua", ",".join(offer["keywords"]))
		for name, value in offer.get("params") or []:
			_text(element, "param", value, name=name)
	return ET.tostring(root, encoding="utf-8", xml_declaration=True)
