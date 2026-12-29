from foss_prom import hooks
from foss_prom.setup import fields


def test_the_app_needs_erpnext_only():
	assert hooks.required_apps == ["erpnext"]


def test_the_jobs():
	assert hooks.scheduler_events == {
		"cron": {
			"*/10 * * * *": ["foss_prom.jobs.import_orders"],
			"*/15 * * * *": ["foss_prom.jobs.push_stock"],
		}
	}


def test_the_sales_order_events_and_the_item_hooks():
	assert hooks.doc_events == {
		"Sales Order": {"validate": "foss_prom.orders.validate", "on_submit": "foss_prom.orders.on_submit"}
	}
	assert hooks.doctype_list_js == {"Item": "public/js/item_list.js"}
	assert hooks.override_doctype_dashboards == {"Item": "foss_prom.items.item_dashboard"}


def test_the_custom_fields_are_prefixed_and_the_written_ones_never_copied():
	custom = fields.custom_fields()
	assert set(custom) == {"Item", "Item Group", "Customer", "Sales Order"}
	for rows in custom.values():
		for row in rows:
			assert row["fieldname"].startswith("prom_") and row.get("insert_after")
	written = [row for doctype in ("Item Group", "Customer", "Sales Order") for row in custom[doctype]]
	for row in written:
		if row["fieldtype"] not in ("Section Break", "Column Break"):
			assert row["read_only"] == 1 and row["no_copy"] == 1, row["fieldname"]
	sales_order = {row["fieldname"]: row for row in custom["Sales Order"]}
	assert sales_order["prom_status"]["allow_on_submit"] == 1
	assert sales_order["prom_payment_status"]["options"].split("\n") == [
		"Unknown",
		"Paid",
		"Unpaid",
		"Refunded",
		"Paid out",
	]
	assert sales_order["prom_order_id"]["search_index"] == 1


def test_the_utm_records():
	assert fields.utm_records() == [
		("UTM Source", "Prom.ua"),
		("UTM Medium", "Portal"),
		("UTM Medium", "Site"),
		("UTM Medium", "Cabinet"),
		("UTM Medium", "Mobile"),
		("UTM Medium", "Bigl"),
	]
