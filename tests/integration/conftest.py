"""Integration tests: the DocTypes, jobs, Desk methods and the feed on a bench with ERPNext, against a fake Prom
transport (no request leaves the machine, no real token is used).

Run from a bench's `sites` folder: `PROM_SITE=test_site PROM_SITES_PATH=<bench>/sites python -m pytest
apps/foss_prom/tests/integration`. They create their own company, users and documents (names start with `Prom Test` or
`PROM-TEST`) and are meant for a throwaway site.
"""

import os

import frappe
import pytest

from tests.fakes import FAKE_TOKEN, FakeTransport, first_page, fixture

SITE = os.environ.get("PROM_SITE", "test_site")
SITES_PATH = os.environ.get("PROM_SITES_PATH", ".")
COMPANY = "Prom Test Company"
ABBR = "PTC"
STORE = "Prom Test Store"
PRICE_LIST = "Prom Test Selling"
ITEMS = ("PROM-TEST-1", "PROM-TEST-2", "PROM-TEST-3")


@pytest.fixture(scope="session", autouse=True)
def site():
	frappe.init(site=SITE, sites_path=SITES_PATH)
	frappe.connect()
	frappe.set_user("Administrator")
	ensure_world()
	frappe.db.commit()
	yield
	frappe.destroy()


@pytest.fixture(autouse=True)
def clean():
	"""Each test in one transaction that is rolled back: the app's commits are switched off meanwhile (its failure
	paths use savepoints, which still work)."""
	frappe.set_user("Administrator")
	frappe.db.delete("Error Log", {"reference_doctype": "Prom Store"})  # Error Logs outlive a rollback
	frappe.db._disable_transaction_control += 1
	yield
	frappe.db._disable_transaction_control -= 1
	frappe.set_user("Administrator")
	frappe.flags.pop("prom_transport", None)
	frappe.db.rollback()


def warehouse():
	return f"Stores - {ABBR}"


def ensure_world():
	if not frappe.db.exists("Company", COMPANY):
		frappe.db.set_value("Currency", "UAH", "enabled", 1)
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": COMPANY,
				"abbr": ABBR,
				"default_currency": "UAH",
				"country": "Ukraine",
				"chart_of_accounts": "Standard",
			}
		).insert()
	if not frappe.db.exists("Price List", PRICE_LIST):
		frappe.get_doc(
			{
				"doctype": "Price List",
				"price_list_name": PRICE_LIST,
				"currency": "UAH",
				"selling": 1,
				"enabled": 1,
			}
		).insert()
	for code in ITEMS:
		if not frappe.db.exists("Item", code):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": code,
					"item_name": f"Вигаданий {code}",
					"item_group": frappe.db.get_value("Item Group", {"is_group": 0}),
					"stock_uom": "Nos",
					"is_stock_item": 1,
					"valuation_rate": 100,
				}
			).insert()
	settings = frappe.get_single("Selling Settings")
	if not settings.customer_group or not settings.territory:
		settings.customer_group = settings.customer_group or frappe.db.get_value(
			"Customer Group", {"is_group": 0}
		)
		settings.territory = settings.territory or frappe.db.get_value("Territory", {"is_group": 0})
		settings.save()


def make_store(**values):
	if frappe.db.exists("Prom Store", STORE):
		frappe.delete_doc("Prom Store", STORE, force=True)
	return frappe.get_doc(
		{
			"doctype": "Prom Store",
			"store_name": STORE,
			"company": COMPANY,
			"api_token": FAKE_TOKEN,
			"enabled": 1,
			"warehouse": warehouse(),
			"price_list": PRICE_LIST,
			"orders_from": "2026-01-01 00:00:00",
			**values,
		}
	).insert()


def order_answers(orders=None, changed=None):
	listed = (orders or fixture("orders_list"))["orders"]
	changes = (changed or {"orders": []})["orders"]

	def answer(params, body):
		if "last_modified_from" in params:
			return first_page("orders", changes)(params, body)
		return first_page("orders", [o for o in listed if o["status"] == params.get("status")])(params, body)

	return {
		"GET /orders/list": answer,
		"POST /orders/set_status": fixture("orders_set_status"),
		"GET /order_status_options/list": fixture("order_status_options"),
		"POST /products/edit": fixture("products_edit"),
		"GET /groups/list": first_page("groups", fixture("groups_list")["groups"]),
		"GET /products/list": first_page("products", fixture("products_list")["products"]),
	}


def use_transport(answers=None):
	transport = FakeTransport(answers or order_answers())
	frappe.flags.prom_transport = transport
	return transport


def make_user(email, roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert()
	user = frappe.get_doc("User", email)
	user.roles = []
	user.add_roles(*roles)
	return email


def link(item, prom_id=None, in_feed=1):
	return frappe.get_doc(
		{
			"doctype": "Prom Item",
			"prom_store": STORE,
			"item_code": item,
			"prom_product_id": prom_id,
			"in_feed": in_feed,
		}
	).insert()


def error_logs(store=STORE):
	return frappe.get_all(
		"Error Log",
		filters={"reference_doctype": "Prom Store", "reference_name": store},
		fields=["method", "error"],
		order_by="creation desc",
	)
