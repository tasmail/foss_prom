"""Prom orders as draft Sales Orders: import, status and payment updates, cancellation and "received" on submit."""

import frappe
from frappe import _
from frappe.utils import (
	escape_html,
	flt,
	get_datetime,
	get_system_timezone,
	now_datetime,
	validate_email_address,
)

from foss_prom import frappe_glue
from foss_prom.prom_api import orders as prom
from foss_prom.prom_api.catalog import CURRENCY
from foss_prom.prom_api.client import PromError

ORDERS_PATH = "/orders/list"
STATUS_PATH = "/orders/set_status"
SAVEPOINT = "prom_order"
PROM_FIELDS = ("prom_store", "prom_order_id", "prom_status", "prom_payment_status", "prom_total")


class OrderSkipped(Exception):
	"""An order that cannot be made now (an unknown product, a bad price); it is retried on the next run."""


def import_store(store):
	"""The 10-minute run of one store: new orders of the ticked statuses, then the changes of imported orders."""
	doc = frappe.get_doc("Prom Store", store)
	if not (doc.enabled and doc.import_orders):
		return None
	client = frappe_glue.client_for(doc)
	timezone = get_system_timezone()
	started = now_datetime()
	summary = {"created": 0, "updated": 0, "cancelled": 0, "failed": 0}
	statuses = [row.status for row in doc.statuses if row.get("import")] or list(prom.DEFAULT_STATUSES)
	created_from = prom.to_prom(get_datetime(doc.orders_from or started), timezone)
	changed_from = get_datetime(doc.orders_cursor or doc.orders_from or started) - prom.OVERLAP
	try:
		for status in statuses:
			for order in client.orders(status=status, date_from=created_from):
				import_one(doc, order, timezone, summary)
		for order in client.orders(last_modified_from=prom.to_prom(changed_from, timezone)):
			update_one(doc, order, summary)
	except PromError as error:
		frappe_glue.log_prom_error(doc.name, error, once_a_day=error.retry)
		frappe.db.commit()
		return summary
	# The cursor moves only after a run that read every page; a failed run is read again from the same point.
	doc.db_set("orders_cursor", started, update_modified=False)
	frappe.db.commit()
	return summary


def existing(store, order_id, open_only=False):
	filters = {"prom_store": store, "prom_order_id": str(order_id)}
	if open_only:
		filters["docstatus"] = ("<", 2)
	return frappe.db.get_value("Sales Order", filters, ["name", "docstatus"], as_dict=True)


def import_one(store, order, timezone, summary):
	"""One new order in its own savepoint: a failure undoes only this order, which is retried on the next run."""
	order_id = str(order.get("id") or "")
	if not order_id or existing(store.name, order_id):
		return
	frappe.db.savepoint(SAVEPOINT)
	try:
		create_order(store, order, timezone)
		summary["created"] += 1
	except Exception as error:  # noqa: BLE001 - one bad order must not stop the run; retried next time
		frappe.db.rollback(save_point=SAVEPOINT)
		summary["failed"] += 1
		text = str(error) if isinstance(error, OrderSkipped) else frappe_glue.error_text(error)
		frappe_glue.log(store.name, text, ORDERS_PATH, order_id=order_id, once_a_day=True)
	frappe.db.commit()


def find_item(store, line):
	"""The Item of an order line: by the store's Prom Item link, else the item code equal to the external id, else
	the item code equal to the SKU."""
	if line["prom_product_id"]:
		item = frappe.db.get_value(
			"Prom Item", {"prom_store": store, "prom_product_id": line["prom_product_id"]}, "item_code"
		)
		if item:
			return item
	for code in (line["external_id"], line["sku"]):
		if code and frappe.db.exists("Item", code):
			return code
	return None


def create_order(store, order, timezone):
	try:
		values = prom.order_values(order, timezone)
		lines = prom.lines(order)
	except (KeyError, ValueError) as error:
		raise OrderSkipped(_("The order has a value that cannot be read: {0}").format(error)) from None
	if not lines:
		raise OrderSkipped(_("The order has no products."))
	items = []
	for line in lines:
		item = find_item(store.name, line)
		if not item:
			raise OrderSkipped(
				_("No Item for the product {0} (SKU {1}, Prom ID {2}).").format(
					line["name"], line["sku"] or "-", line["prom_product_id"] or "-"
				)
			)
		items.append(
			{
				"item_code": item,
				"qty": line["qty"],
				"rate": line["rate"],
				# An ERPNext without `flag_zero_rates_entered` puts the list price for a rate of 0.
				"discount_percentage": 0 if line["rate"] else 100,
				"warehouse": store.warehouse,
				"delivery_date": values["delivery_date"],
			}
		)
	sales_order = frappe.new_doc("Sales Order")
	sales_order.update(
		{
			"company": store.company,
			"customer": find_or_create_customer(order),
			"order_type": "Sales",
			"currency": CURRENCY,  # whatever the currency of the price list is
			"selling_price_list": store.price_list,
			"set_warehouse": store.warehouse,
			"ignore_pricing_rule": 1,
			"prom_store": store.name,
			"items": items,
			**values,
		}
	)
	if not values["utm_medium"] or not frappe.db.exists("UTM Medium", values["utm_medium"]):
		sales_order.utm_medium = None
	if not frappe.db.exists("UTM Source", prom.UTM_SOURCE):
		sales_order.utm_source = None
	if store.taxes_and_charges:
		sales_order.taxes_and_charges = store.taxes_and_charges
		sales_order.append_taxes_from_master()
	set_nova_poshta(store, order, sales_order)
	sales_order.flags.prom_import = True
	sales_order.insert(ignore_permissions=True)
	if sales_order.prom_total_differs:
		message = _(
			"The total of this order is {0}, but {1} on Prom. Check the prices, discounts and promo codes before you submit it."
		)
		sales_order.add_comment(
			"Comment", escape_html(message.format(prom_amount(sales_order), sales_order.prom_total))
		)
	note = prom.note(order)
	if note:
		text = "<br>".join(f"{escape_html(_(label))}: {escape_html(value)}" for label, value in note)
		sales_order.add_comment("Comment", text)
	return sales_order.name


def find_or_create_customer(order):
	"""The Customer of the buyer's Prom id; a buyer without one always gets a new Customer (never searched)."""
	client_id = prom.client_id(order)
	if client_id:
		name = frappe.db.get_value("Customer", {"prom_client_id": client_id})
		if name:
			return name
	settings = frappe.get_cached_doc("Selling Settings")
	customer = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": prom.customer_name(order),
			"customer_type": "Individual",
			"customer_group": settings.customer_group
			or frappe.db.get_value("Customer Group", {"is_group": 0}),
			"territory": settings.territory or frappe.db.get_value("Territory", {"is_group": 0}),
			"prom_client_id": client_id,
		}
	).insert(ignore_permissions=True)
	last, first, middle = prom.names(order)
	contact = frappe.get_doc(
		{
			"doctype": "Contact",
			"first_name": first or last or customer.customer_name,
			"middle_name": middle,
			"last_name": last if first else "",
			"links": [{"link_doctype": "Customer", "link_name": customer.name}],
		}
	)
	if order.get("phone"):
		contact.append(
			"phone_nos", {"phone": order["phone"], "is_primary_phone": 1, "is_primary_mobile_no": 1}
		)
	email = validate_email_address((order.get("email") or "").strip())  # a malformed one is left out
	if email:
		contact.append("email_ids", {"email_id": email, "is_primary": 1})
	contact.insert(ignore_permissions=True)
	return customer.name


def nova_poshta_installed():
	return "foss_nova_poshta" in frappe.get_installed_apps()


def branch_lookup(ref):
	branch = frappe.db.get_value("Nova Poshta Branch", ref, ["city", "branch_type"], as_dict=True)
	return (branch.city, branch.branch_type == "Parcel locker") if branch else None


def set_nova_poshta(store, order, sales_order):
	"""With the Nova Poshta Delivery app and a rule set in the store: the rule and the `np_` fields of the order."""
	if not (store.get("np_shipping_rule") and nova_poshta_installed()):
		return
	values = prom.nova_poshta_values(order, branch_lookup)
	if values:
		sales_order.shipping_rule = store.np_shipping_rule
		sales_order.update(values)


def update_one(store, order, summary):
	"""Status and payment of an imported order; a cancellation on Prom cancels the submitted Sales Order."""
	order_id = str(order.get("id") or "")
	found = existing(store.name, order_id, open_only=True) if order_id else None
	if not found:
		return
	sales_order = frappe.get_doc("Sales Order", found.name)
	status = order.get("status") or ""
	changes = {}
	if (sales_order.prom_status or "") != status:
		changes["prom_status"] = status
	payment = prom.payment_status(order)
	if sales_order.prom_payment_status != payment:
		changes["prom_payment_status"] = payment
	if changes:
		sales_order.db_set(changes)
		summary["updated"] += 1
	if prom.is_cancelled(status) and sales_order.docstatus == 1:
		frappe.db.savepoint(SAVEPOINT)
		try:
			sales_order.reload()
			sales_order.cancel()
			summary["cancelled"] += 1
		except Exception as error:  # noqa: BLE001 - e.g. a linked Delivery Note; logged and commented
			frappe.db.rollback(save_point=SAVEPOINT)
			text = frappe_glue.error_text(error)
			frappe_glue.log(store.name, text, ORDERS_PATH, order_id=order_id, once_a_day=True)
			message = _("The order was cancelled on Prom, but this Sales Order could not be cancelled: {0}")
			frappe.get_doc("Sales Order", found.name).add_comment(
				"Comment", escape_html(message.format(text))
			)
	frappe.db.commit()


def prom_amount(doc):
	"""The total to compare with Prom's, which has no delivery cost: without the charge of the Shipping Rule."""
	account = doc.shipping_rule and frappe.db.get_value("Shipping Rule", doc.shipping_rule, "account")
	delivery = sum(
		flt(row.tax_amount)
		for row in doc.taxes
		if account and row.charge_type == "Actual" and row.account_head == account
	)
	return flt(doc.grand_total - delivery, 2)


def validate(doc, method=None):
	"""Only the import writes the Prom fields: any other save keeps the stored values. One open Sales Order per Prom
	order and store (a cancelled one does not count), marked while its total is not Prom's."""
	if not doc.flags.prom_import:
		saved = doc.get_doc_before_save()
		for field in PROM_FIELDS:
			doc.set(field, saved.get(field) if saved else None)
	doc.prom_total_differs = 0
	if not (doc.prom_store and doc.prom_order_id):
		return
	doc.prom_total_differs = int(abs(prom_amount(doc) - flt(doc.prom_total)) >= 0.01)
	other = frappe.db.get_value(
		"Sales Order",
		{
			"prom_store": doc.prom_store,
			"prom_order_id": doc.prom_order_id,
			"docstatus": ("<", 2),
			"name": ("!=", doc.name),
		},
	)
	if other:
		frappe.throw(_("Prom order {0} is already in Sales Order {1}.").format(doc.prom_order_id, other))


def on_submit(doc, method=None):
	"""Submitting the order tells Prom it is received, unless it is cancelled there; sent after the commit, never
	blocking the submit."""
	if doc.get("prom_store") and doc.get("prom_order_id") and not prom.is_cancelled(doc.prom_status):
		frappe.enqueue(
			"foss_prom.orders.send_received",
			queue="short",
			enqueue_after_commit=True,
			store=doc.prom_store,
			order_id=doc.prom_order_id,
		)


def send_received(store, order_id):
	doc = frappe.get_doc("Prom Store", store)
	if not doc.enabled:
		return
	try:
		answer = frappe_glue.client_for(doc).set_order_status([order_id], prom.RECEIVED)
	except PromError as error:
		frappe_glue.log_prom_error(doc.name, error, order_id=order_id)
		return
	if int(order_id) not in [int(i) for i in answer.get("processed_ids") or []]:
		frappe_glue.log(
			doc.name,
			answer.get("warning_message") or _('Prom did not set the status "received".'),
			STATUS_PATH,
			order_id=order_id,
		)
