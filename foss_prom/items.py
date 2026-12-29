"""The Item side: the list action "Add to Prom store" and the Prom links among the Item's connections."""

import json

import frappe
from frappe import _


@frappe.whitelist()
def add_items(store, items):
	"""Links the selected Items to a store (in the feed); Items already linked are left as they are."""
	frappe.has_permission("Prom Item", "create", throw=True)
	if not frappe.db.exists("Prom Store", store):
		frappe.throw(_("Prom Store {0} does not exist.").format(store))
	codes = json.loads(items) if isinstance(items, str) else list(items or [])
	added = 0
	for code in codes:
		if not frappe.db.exists("Item", code):
			continue
		if frappe.db.get_value("Item", code, "has_variants"):
			continue  # a template is never an offer: add its variants
		if frappe.db.exists("Prom Item", {"prom_store": store, "item_code": code}):
			continue
		frappe.get_doc(
			{"doctype": "Prom Item", "prom_store": store, "item_code": code, "in_feed": 1}
		).insert()
		added += 1
	return added


def item_dashboard(data):
	data.setdefault("transactions", []).append({"label": _("Prom"), "items": ["Prom Item"]})
	return data
