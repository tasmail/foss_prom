import frappe
import pytest

from foss_prom import stock
from tests.integration.conftest import (
	COMPANY,
	ITEMS,
	PRICE_LIST,
	STORE,
	error_logs,
	link,
	make_store,
	use_transport,
	warehouse,
)


def receive(item, qty):
	entry = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Receipt",
			"company": frappe.db.get_value("Prom Store", STORE, "company"),
			"items": [{"item_code": item, "qty": qty, "t_warehouse": warehouse(), "basic_rate": 100}],
		}
	).insert()
	entry.submit()


def price(item, rate, **extra):
	frappe.get_doc(
		{
			"doctype": "Item Price",
			"item_code": item,
			"price_list": PRICE_LIST,
			"price_list_rate": rate,
			**extra,
		}
	).insert()


def rule(item, min_qty, rate, **extra):
	frappe.get_doc(
		{
			"doctype": "Pricing Rule",
			"title": f"Prom Test {item} {min_qty}",
			"apply_on": "Item Code",
			"price_or_product_discount": "Price",
			"items": [{"item_code": item}],
			"selling": 1,
			"min_qty": min_qty,
			"rate_or_discount": "Rate",
			"rate": rate,
			"for_price_list": PRICE_LIST,
			"company": COMPANY,
			"currency": "UAH",
			**extra,
		}
	).insert()


def customer():
	name = "Prom Test Customer"
	if not frappe.db.exists("Customer", name):
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
				"territory": frappe.db.get_value("Territory", {"is_group": 0}),
			}
		).insert()
	return name


def test_every_linked_item_is_pushed_with_stock_minus_reserved_price_and_wholesale():
	make_store(push_wholesale=1, mark_in_stock=1)
	link(ITEMS[0], "800000001")
	link(ITEMS[1], "800000002")
	link(ITEMS[2])  # no Prom id: not pushed
	receive(ITEMS[0], 5)
	frappe.db.set_value("Bin", {"item_code": ITEMS[0], "warehouse": warehouse()}, "reserved_qty", 2)
	price(ITEMS[0], 1234.5)
	price(ITEMS[0], 999, customer=customer())  # a customer's price is not the plain one
	rule(ITEMS[0], 10, 1100)
	rule(ITEMS[0], 50, 1000)
	rule(
		ITEMS[0],
		5,
		1,
		applicable_for="Customer Group",
		customer_group=frappe.db.get_value("Customer Group", {}),
	)
	transport = use_transport()
	assert stock.push_store(STORE) == 2
	body = transport.calls("POST /products/edit")[0]["body"]
	assert sorted(body, key=lambda r: r["id"]) == [
		{
			"id": 800000001,
			"presence": "available",
			"quantity_in_stock": 3,
			"price": 1234.5,
			"prices": [
				{"price": 1100.0, "minimum_order_quantity": 10.0},
				{"price": 1000.0, "minimum_order_quantity": 50.0},
			],
			"in_stock": True,
		},
		{
			"id": 800000002,
			"presence": "not_available",
			"quantity_in_stock": 0,
			"prices": [],
			"in_stock": False,
		},
	]
	log = error_logs()[0]
	assert "800000002: Товар не знайдено" in log.error and "Call: /products/edit" in log.error


def test_without_wholesale_no_grid_is_sent_and_a_disabled_store_sends_nothing():
	make_store()
	link(ITEMS[0], "800000001")
	transport = use_transport()
	stock.push_store(STORE)
	assert "prices" not in transport.calls("POST /products/edit")[0]["body"][0]
	store = frappe.get_doc("Prom Store", STORE)
	store.enabled = 0
	store.save()
	transport = use_transport()
	assert stock.push_store(STORE) is None and transport.requests == []


def test_a_group_warehouse_counts_its_children():
	make_store()
	receive(ITEMS[0], 4)
	parent = frappe.db.get_value("Warehouse", warehouse(), "parent_warehouse")
	assert stock.quantities([ITEMS[0]], parent) == {ITEMS[0]: 4}


def test_a_prom_id_that_is_not_a_number_does_not_stop_the_push():
	make_store()
	link(ITEMS[0], "800000001")
	bad = link(ITEMS[1], "800000002")
	bad.prom_product_id = "abc"
	with pytest.raises(frappe.ValidationError, match="not a number"):
		bad.save()
	frappe.db.set_value("Prom Item", bad.name, "prom_product_id", "abc")  # stored before the check
	transport = use_transport()
	assert stock.push_store(STORE) == 1
	assert [r["id"] for r in transport.calls("POST /products/edit")[0]["body"]] == [800000001]
	assert f"{ITEMS[1]}: The Prom product ID abc is not a number." in error_logs()[0].error


def test_a_price_without_a_uom_is_found_and_the_one_with_the_uom_wins():
	price(ITEMS[0], 70)
	frappe.db.set_value("Item Price", {"item_code": ITEMS[0], "price_list": PRICE_LIST}, "uom", None)
	assert stock.prices([ITEMS[0]], PRICE_LIST) == {ITEMS[0]: 70}
	price(ITEMS[0], 80)
	assert stock.prices([ITEMS[0]], PRICE_LIST) == {ITEMS[0]: 80}


def test_prices_in_another_currency_are_not_pushed():
	frappe.db.set_value("Price List", PRICE_LIST, "currency", "EUR")
	make_store(push_wholesale=1)
	link(ITEMS[0], "800000001")
	price(ITEMS[0], 30)
	rule(ITEMS[0], 10, 25, currency="EUR")
	transport = use_transport()
	stock.push_store(STORE)
	row = transport.calls("POST /products/edit")[0]["body"][0]
	assert "quantity_in_stock" in row and "price" not in row and "prices" not in row
