import secrets
from urllib.parse import urlencode

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_url

from foss_prom import frappe_glue
from foss_prom.prom_api.client import PromError
from foss_prom.prom_api.orders import DEFAULT_STATUSES

FEED_METHOD = "/api/method/foss_prom.feed.products"


def new_feed_key():
	return secrets.token_urlsafe(24)


class PromStore(Document):
	def onload(self):
		self.set_onload("nova_poshta", "foss_nova_poshta" in frappe.get_installed_apps())

	def before_insert(self):
		self.feed_key = new_feed_key()

	def validate(self):
		company_of = {
			"Warehouse": self.warehouse,
			"Sales Taxes and Charges Template": self.taxes_and_charges,
			"Shipping Rule": self.np_shipping_rule,
		}
		for doctype, name in company_of.items():
			if name and frappe.db.get_value(doctype, name, "company") != self.company:
				frappe.throw(
					_("{0} {1} does not belong to company {2}.").format(_(doctype), name, self.company)
				)
		if self.price_list and not frappe.db.get_value("Price List", self.price_list, "selling"):
			frappe.throw(_("Price List {0} is not a selling price list.").format(self.price_list))


def store_for(name, permission="write"):
	"""The store for a Desk method: only System Manager acts on it (the DocType is theirs alone)."""
	frappe.only_for("System Manager")
	doc = frappe.get_doc("Prom Store", name)
	doc.check_permission(permission)
	return doc


@frappe.whitelist()
def test_connection(store):
	"""Asks Prom for the order statuses with the saved token: yes, or Prom's own error text."""
	doc = store_for(store)
	try:
		frappe_glue.client_for(doc).order_statuses()
	except PromError as error:
		return {"ok": 0, "message": _(error.message)}
	return {"ok": 1, "message": _("The connection to Prom works.")}


@frappe.whitelist()
def load_statuses(store):
	"""Fills the status table from Prom; the ticks of statuses already there are kept, new pending and paid are ticked."""
	doc = store_for(store)
	try:
		options = frappe_glue.client_for(doc).order_statuses()
	except PromError as error:
		frappe_glue.throw(error)
	ticked = {row.status: row.get("import") for row in doc.statuses}
	first_load = not doc.statuses
	doc.set("statuses", [])
	for option in options:
		status = str(option.get("name") or "")
		if not status:
			continue
		doc.append(
			"statuses",
			{
				"status": status,
				"title": option.get("title") or status,
				"import": ticked.get(status, 1 if first_load and status in DEFAULT_STATUSES else 0),
			},
		)
	doc.save()
	return len(doc.statuses)


@frappe.whitelist()
def import_orders_now(store):
	doc = store_for(store)
	frappe_glue.require_enabled(doc)
	frappe_glue.enqueue_store("foss_prom.orders.import_store", doc.name)
	return _("Order import started; new orders appear in a minute or two.")


@frappe.whitelist()
def push_stock_now(store):
	doc = store_for(store)
	frappe_glue.require_enabled(doc)
	frappe_glue.enqueue_store("foss_prom.stock.push_store", doc.name)
	return _("Sending stock and prices to Prom started.")


@frappe.whitelist()
def feed_url(store):
	"""The feed address with the key, built on request for System Manager and never stored."""
	doc = store_for(store)
	key = doc.get_password("feed_key", raise_exception=False)
	if not key:
		key = renew_key(doc)
	return get_url(f"{FEED_METHOD}?{urlencode({'store': doc.name, 'key': key})}")


@frappe.whitelist()
def renew_feed_key(store):
	"""A new feed key: the old address stops working at once and the new one must be put into the Prom cabinet."""
	doc = store_for(store)
	renew_key(doc)
	return feed_url(store)


def renew_key(doc):
	key = new_feed_key()
	doc.feed_key = key
	doc.save()
	return key
