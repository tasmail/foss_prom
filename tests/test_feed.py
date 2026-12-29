import xml.etree.ElementTree as ET

from foss_prom.prom_api import feed


def offers():
	return [
		{
			"id": "PROM-TEST-1",
			"name": "Вигаданий товар один",
			"price": 1234.5,
			"wholesale": [(50, 1000), (10, 1100)],
			"category": "Вигадані дрібниці",
			"description": "<p>Опис]]> & <b>жирний</b></p>",
			"picture": "https://shop.example.com/files/one.jpg",
			"quantity": 7,
			"is_stock_item": 1,
			"available": True,
			"keywords": ["вигадка", "тест"],
		},
		{
			"id": "T-SHIRT-RED",
			"name": "Футболка червона",
			"price": 300,
			"group_id": "T-SHIRT",
			"category": "Одяг",
			"quantity": 0,
			"available": False,
			"params": [("Колір", "Червоний")],
		},
		{"id": "SERVICE", "name": "Послуга", "price": None, "is_stock_item": 0, "quantity": None},
	]


def parse():
	categories = [
		{"id": "Вигадані товари", "name": "Вигадані товари", "parent": ""},
		{"id": "Вигадані дрібниці", "name": "Вигадані дрібниці", "parent": "Вигадані товари"},
	]
	data = feed.build("2026-12-29 10:00", "UAH", 1, categories, offers())
	assert data.startswith(b"<?xml version='1.0' encoding='utf-8'?>")
	return ET.fromstring(data)


def test_the_feed_is_well_formed_with_currency_and_categories():
	root = parse()
	assert root.tag == "yml_catalog" and root.get("date") == "2026-12-29 10:00"
	currency = root.find("shop/currencies/currency")
	assert currency.attrib == {"id": "UAH", "rate": "1"}
	categories = root.findall("shop/categories/category")
	assert [(c.get("id"), c.get("parentId"), c.text) for c in categories] == [
		("Вигадані товари", None, "Вигадані товари"),
		("Вигадані дрібниці", "Вигадані товари", "Вигадані дрібниці"),
	]


def test_an_offer_with_a_wholesale_grid():
	offer = parse().find("shop/offers/offer[@id='PROM-TEST-1']")
	assert offer.attrib == {"id": "PROM-TEST-1", "available": "true", "selling_type": "u"}
	assert offer.findtext("name") == offer.findtext("name_ua") == "Вигаданий товар один"
	assert offer.findtext("price") == "1234.50" and offer.findtext("currencyId") == "UAH"
	assert [(p.findtext("value"), p.findtext("quantity")) for p in offer.findall("prices/price")] == [
		("1100.00", "10"),
		("1000.00", "50"),
	]
	assert (
		offer.findtext("vendorCode") == "PROM-TEST-1" and offer.findtext("categoryId") == "Вигадані дрібниці"
	)
	assert offer.findtext("picture") == "https://shop.example.com/files/one.jpg"
	assert offer.findtext("quantity_in_stock") == "7" and offer.findtext("keywords_ua") == "вигадка,тест"


def test_descriptions_are_escaped_text_that_reads_back_unchanged():
	offer = parse().find("shop/offers/offer[@id='PROM-TEST-1']")
	assert offer.findtext("description") == "<p>Опис]]> & <b>жирний</b></p>"
	assert offer.findtext("description_ua") == offer.findtext("description")
	assert offer.find("description/b") is None  # item text never becomes markup of the feed


def test_a_variant_and_a_service():
	root = parse()
	variant = root.find("shop/offers/offer[@id='T-SHIRT-RED']")
	assert variant.get("group_id") == "T-SHIRT" and variant.get("available") == "false"
	assert variant.get("selling_type") == "r" and variant.findtext("quantity_in_stock") == "0"
	assert [(p.get("name"), p.text) for p in variant.findall("param")] == [("Колір", "Червоний")]
	assert variant.find("picture") is None and variant.find("description") is None
	service = root.find("shop/offers/offer[@id='SERVICE']")
	assert service.get("selling_type") == "s" and service.find("price") is None
	assert service.find("quantity_in_stock") is None and service.find("categoryId") is None


def test_selling_type():
	assert feed.selling_type({"wholesale": [(1, 2)]}) == "u"
	assert feed.selling_type({}) == "r" and feed.selling_type({"is_stock_item": 0}) == "s"
