import frappe

from foss_prom import catalog_import
from tests.integration.conftest import (
	ITEMS,
	PRICE_LIST,
	STORE,
	error_logs,
	make_store,
	use_transport,
	warehouse,
)


def prom_items():
	return {
		row.prom_product_id: row
		for row in frappe.get_all(
			"Prom Item", filters={"prom_store": STORE}, fields=["item_code", "prom_product_id", "in_feed"]
		)
	}


def test_import_creates_groups_items_links_prices_and_a_draft_stock_reconciliation():
	make_store()
	use_transport()
	message = catalog_import.run(STORE, "uk", rename=0, prices=1, stock_warehouse=warehouse())
	assert "2 linked, 1 created" in message
	assert frappe.db.get_value(
		"Item Group", {"prom_group_id": "600000003"}, "parent_item_group"
	) == frappe.db.get_value("Item Group", {"prom_group_id": "600000002"})
	links = prom_items()
	assert links["800000001"].item_code == ITEMS[0]  # by SKU
	assert links["800000002"].item_code == ITEMS[1]  # by external id
	service = frappe.get_doc("Item", links["800000003"].item_code)
	assert service.item_code == "PROM-800000003" and service.item_name == "Вигадана послуга"
	assert service.is_stock_item == 0 and all(row.in_feed for row in links.values())
	assert (
		frappe.db.get_value(
			"Item Price", {"item_code": ITEMS[0], "price_list": PRICE_LIST}, "price_list_rate"
		)
		== 1234.5
	)
	rules = frappe.get_all(
		"Pricing Rule",
		filters={"title": f"Prom {STORE}: {ITEMS[0]}"},
		fields=["min_qty", "rate"],
		order_by="min_qty",
	)
	assert [(r.min_qty, r.rate) for r in rules] == [(10, 1100), (50, 1000)]
	reconciliation = frappe.get_all(
		"Stock Reconciliation", filters={"docstatus": 0}, pluck="name", order_by="creation desc"
	)
	doc = frappe.get_doc("Stock Reconciliation", reconciliation[0])
	assert {(r.item_code, r.qty) for r in doc.items} == {(ITEMS[0], 7)}
	comments = frappe.get_all(
		"Comment", filters={"reference_name": STORE, "comment_type": "Comment"}, pluck="content"
	)
	assert any("2 linked" in c for c in comments)


def test_a_second_import_relinks_and_replaces_the_wholesale_rules_and_renames():
	make_store()
	use_transport()
	catalog_import.run(STORE, "uk", prices=1)
	use_transport()
	message = catalog_import.run(STORE, "ru", rename=1, prices=1)
	assert "3 linked, 0 created" in message
	assert frappe.db.get_value("Item", ITEMS[0], "item_name") == "Вымышленный товар один"
	assert frappe.db.exists("Item Group", "Вымышленные мелочи")
	assert len(frappe.get_all("Pricing Rule", filters={"title": f"Prom {STORE}: {ITEMS[0]}"})) == 2


def test_a_prom_failure_stops_the_import_with_a_message():
	make_store()
	use_transport({"GET /groups/list": (401, {"error": "no"})})
	assert "token" in catalog_import.run(STORE)
	assert "HTTP status: 401" in error_logs()[0].error


def test_hryvnia_prices_are_not_written_into_a_price_list_in_another_currency():
	frappe.db.set_value("Price List", PRICE_LIST, "currency", "EUR")
	make_store()
	use_transport()
	message = catalog_import.run(STORE, "uk", prices=1)
	assert "The prices of 3 products were not written" in message and "2 linked, 1 created" in message
	assert not frappe.db.exists("Item Price", {"price_list": PRICE_LIST})
	assert not frappe.db.exists("Pricing Rule", {"for_price_list": PRICE_LIST})


def test_the_import_updates_a_price_without_a_uom():
	frappe.get_doc(
		{"doctype": "Item Price", "item_code": ITEMS[0], "price_list": PRICE_LIST, "price_list_rate": 1}
	).insert()
	frappe.db.set_value("Item Price", {"item_code": ITEMS[0], "price_list": PRICE_LIST}, "uom", None)
	make_store()
	use_transport()
	catalog_import.run(STORE, "uk", prices=1)
	rates = frappe.get_all(
		"Item Price", {"item_code": ITEMS[0], "price_list": PRICE_LIST}, pluck="price_list_rate"
	)
	assert rates == [1234.5]
