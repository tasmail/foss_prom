import xml.etree.ElementTree as ET

import frappe

from foss_prom import feed
from tests.integration.conftest import ITEMS, PRICE_LIST, STORE, error_logs, link, make_store
from tests.integration.test_stock import price, receive


def key():
	return frappe.get_doc("Prom Store", STORE).get_password("feed_key")


def test_unknown_store_disabled_store_and_wrong_key_get_the_same_bare_403():
	make_store()
	answers = [
		feed.products(STORE, "wrong"),
		feed.products("No Such Store", key()),
		feed.products(STORE, None),
		feed.products(None, None),
		feed.products(["list"], key()),
	]
	store = frappe.get_doc("Prom Store", STORE)
	store.enabled = 0
	store.save()
	answers.append(feed.products(STORE, key()))
	assert {(a.status_code, a.get_data()) for a in answers} == {(403, b"Forbidden")}
	assert error_logs() == []


def test_the_right_key_gets_the_xml_of_the_items_in_the_feed():
	make_store()
	link(ITEMS[0], "800000001")
	link(ITEMS[1], in_feed=0)
	link(ITEMS[2])
	frappe.db.set_value(
		"Item", ITEMS[0], {"image": "/files/prom-test.jpg", "prom_description": "<p>Опис</p>"}
	)
	frappe.db.set_value("Item", ITEMS[2], "image", "/private/files/secret.jpg")
	receive(ITEMS[0], 3)
	price(ITEMS[0], 250)
	answer = feed.products(STORE, key())
	assert answer.status_code == 200 and answer.content_type == "application/xml; charset=utf-8"
	root = ET.fromstring(answer.get_data())
	assert root.find("shop/currencies/currency").attrib == {"id": "UAH", "rate": "1"}
	offers = {o.get("id"): o for o in root.findall("shop/offers/offer")}
	assert set(offers) == {ITEMS[0], ITEMS[2]}
	one = offers[ITEMS[0]]
	assert one.get("available") == "true" and one.findtext("price") == "250.00"
	assert one.findtext("quantity_in_stock") == "3" and one.findtext("description") == "<p>Опис</p>"
	assert one.findtext("picture").endswith("/files/prom-test.jpg") and one.findtext("picture").startswith(
		"http"
	)
	three = offers[ITEMS[2]]
	assert three.find("picture") is None and three.get("available") == "false" and three.find("price") is None
	group = frappe.db.get_value("Item", ITEMS[0], "item_group")
	assert group in {c.get("id") for c in root.findall("shop/categories/category")}


def test_a_template_is_never_an_offer_its_variant_is_with_params():
	make_store()
	if not frappe.db.exists("Item Attribute", "Prom Test Colour"):
		frappe.get_doc(
			{
				"doctype": "Item Attribute",
				"attribute_name": "Prom Test Colour",
				"item_attribute_values": [{"attribute_value": "Червоний", "abbr": "RED"}],
			}
		).insert()
	template = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": "PROM-TEST-TPL",
			"item_group": frappe.db.get_value("Item Group", {"is_group": 0}),
			"stock_uom": "Nos",
			"has_variants": 1,
			"attributes": [{"attribute": "Prom Test Colour"}],
		}
	).insert()
	from erpnext.controllers.item_variant import create_variant

	variant = create_variant(template.name, {"Prom Test Colour": "Червоний"})
	variant.insert()
	frappe.get_doc(
		{"doctype": "Prom Item", "prom_store": STORE, "item_code": variant.name, "in_feed": 1}
	).insert()
	frappe.db.sql(
		"insert into `tabProm Item` (name, prom_store, item_code, in_feed) values ('t', %s, %s, 1)",
		(STORE, template.name),
	)
	root = ET.fromstring(feed.products(STORE, key()).get_data())
	offers = {o.get("id"): o for o in root.findall("shop/offers/offer")}
	assert set(offers) == {variant.name}
	assert offers[variant.name].get("group_id") == template.name
	assert [(p.get("name"), p.text) for p in offers[variant.name].findall("param")] == [
		("Prom Test Colour", "Червоний")
	]


def test_a_foreign_currency_needs_a_stored_rate_and_a_failure_is_a_bare_500_without_the_key():
	make_store()
	link(ITEMS[0])
	frappe.db.set_value("Currency", "EUR", "enabled", 1)
	frappe.db.set_value("Price List", PRICE_LIST, "currency", "EUR")
	answer = feed.products(STORE, key())
	assert answer.status_code == 500 and answer.get_data() == b""
	log = error_logs()[0]
	assert (
		"Currency Exchange from EUR to UAH" in log.error
		and key() not in str(log)
		and key() not in str(frappe.get_all("Error Log", fields=["*"], limit=1))
	)
	frappe.get_doc(
		{
			"doctype": "Currency Exchange",
			"date": frappe.utils.nowdate(),
			"from_currency": "EUR",
			"to_currency": "UAH",
			"exchange_rate": 45.5,
			"for_selling": 1,
		}
	).insert()
	root = ET.fromstring(feed.products(STORE, key()).get_data())
	assert root.find("shop/currencies/currency").attrib == {"id": "EUR", "rate": "45.5"}
