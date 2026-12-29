"""A Nova Poshta city, branch and Shipping Rule for the tests on a site with `foss_nova_poshta` (fictional refs)."""

import frappe

from tests.integration.conftest import COMPANY

CITY = "00000000-0000-4000-8000-000000000101"
BRANCH = "00000000-0000-4000-8000-000000000201"
RULE = "Prom Test Nova Poshta"


def make_branch():
	if not frappe.db.exists("Nova Poshta City", CITY):
		frappe.get_doc({"doctype": "Nova Poshta City", "name": CITY, "city_name": "Вигадане"}).insert(
			ignore_permissions=True
		)
	if not frappe.db.exists("Nova Poshta Branch", BRANCH):
		frappe.get_doc(
			{
				"doctype": "Nova Poshta Branch",
				"name": BRANCH,
				"description": "Відділення №1",
				"number": "1",
				"branch_type": "Branch",
				"city": CITY,
			}
		).insert(ignore_permissions=True)


def make_rule():
	if not frappe.db.exists("Shipping Rule", RULE):
		frappe.get_doc(
			{
				"doctype": "Shipping Rule",
				"label": RULE,
				"shipping_rule_type": "Selling",
				"calculate_based_on": "Fixed",
				"shipping_amount": 0,
				"company": COMPANY,
				"account": frappe.db.get_value(
					"Account", {"company": COMPANY, "is_group": 0, "root_type": "Expense"}
				),
				"cost_center": frappe.db.get_value("Cost Center", {"company": COMPANY, "is_group": 0}),
				"np_delivery": 1,
			}
		).insert(ignore_permissions=True)
	return RULE
