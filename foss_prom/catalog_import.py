"""Import from Prom: the store's groups and products become Item Groups, Items and Prom Items (a background job)."""

import frappe
from frappe import _
from frappe.utils import escape_html, nowdate

from foss_prom import frappe_glue
from foss_prom.prom.doctype.prom_store.prom_store import store_for
from foss_prom.prom_api import catalog
from foss_prom.prom_api.client import PromError

LANGUAGES = ("uk", "ru")
NAME_LENGTH = 140
SAVEPOINT = "prom_import"


@frappe.whitelist()
def start(store, language="uk", rename=0, prices=0, stock_warehouse=None):
	doc = store_for(store)
	frappe_glue.require_enabled(doc)
	if language not in LANGUAGES:
		frappe.throw(_("Choose the language of the names."))
	if stock_warehouse and frappe.db.get_value("Warehouse", stock_warehouse, "company") != doc.company:
		frappe.throw(_("Warehouse {0} does not belong to company {1}.").format(stock_warehouse, doc.company))
	frappe_glue.enqueue_store(
		"foss_prom.catalog_import.run",
		doc.name,
		language=language,
		rename=int(rename or 0),
		prices=int(prices or 0),
		stock_warehouse=stock_warehouse or None,
		user=frappe.session.user,
	)
	return _("Import from Prom started; a summary appears here when it is done.")


def run(store, language="uk", rename=0, prices=0, stock_warehouse=None, user=None):
	doc = frappe.get_doc("Prom Store", store)
	try:
		summary = import_catalog(doc, language, rename, prices, stock_warehouse)
	except PromError as error:
		frappe_glue.log_prom_error(doc.name, error)
		message = _("Import from Prom stopped: {0}").format(_(error.message))
	else:
		message = _("Import from Prom: {0} linked, {1} created, {2} renamed, {3} skipped.").format(
			summary["linked"], summary["created"], summary["renamed"], summary["skipped"]
		)
		if summary["unpriced"]:
			message += " " + _(
				"The prices of {0} products were not written: their currency on Prom is not the currency of the price list."
			).format(summary["unpriced"])
		if summary["reconciliation"]:
			message += " " + _("Draft Stock Reconciliation {0} holds the Prom stock.").format(
				summary["reconciliation"]
			)
	doc.add_comment("Comment", escape_html(message))
	frappe.db.commit()
	if user:
		frappe.publish_realtime("msgprint", message, user=user)
	return message


def root_group():
	return frappe.db.get_value(
		"Item Group", {"parent_item_group": ("in", ("", None))}, "name"
	) or frappe.db.get_value("Item Group", {"is_group": 1}, "name", order_by="lft")


def import_groups(rows, rename, summary):
	"""`{prom group id: Item Group}`: linked by `prom_group_id`, then by name; missing groups are created."""
	root = root_group()
	mapping = {}
	for row in rows:
		name = frappe.db.get_value("Item Group", {"prom_group_id": row["id"]})
		if not name:
			by_name = frappe.db.get_value("Item Group", row["name"], ["name", "prom_group_id"], as_dict=True)
			if by_name and not by_name.prom_group_id:
				name = by_name.name
				frappe.db.set_value("Item Group", name, "prom_group_id", row["id"])
		parent = mapping.get(row["parent"]) or root
		if name:
			if row["is_group"]:
				frappe.db.set_value("Item Group", name, "is_group", 1)
			if rename and name != row["name"] and not frappe.db.exists("Item Group", row["name"]):
				name = frappe.rename_doc("Item Group", name, row["name"], force=True)
				summary["renamed"] += 1
		else:
			taken = frappe.db.exists("Item Group", row["name"])
			frappe.db.set_value("Item Group", parent, "is_group", 1)
			name = (
				frappe.get_doc(
					{
						"doctype": "Item Group",
						"item_group_name": f"{row['name']} ({row['id']})" if taken else row["name"],
						"parent_item_group": parent,
						"is_group": row["is_group"],
						"prom_group_id": row["id"],
					}
				)
				.insert(ignore_permissions=True)
				.name
			)
		mapping[row["id"]] = name
	return mapping


def find_item(store, row):
	"""The Item of a Prom product: the store's link, then the item code equal to the external id, then to the SKU,
	then the one Item with exactly this name when the product has no SKU."""
	item = frappe.db.get_value(
		"Prom Item", {"prom_store": store, "prom_product_id": row["prom_product_id"]}, "item_code"
	)
	if item:
		return item
	for code in (row["external_id"], row["sku"]):
		if code and frappe.db.exists("Item", code):
			return code
	if not row["sku"] and row["name"]:
		found = frappe.get_all("Item", filters={"item_name": row["name"]}, pluck="name", limit=2)
		if len(found) == 1:
			return found[0]
	return None


def uom_for(name):
	for candidate in (name, f"{name}."):
		if candidate and frappe.db.exists("UOM", candidate):
			return candidate
	return frappe.db.get_single_value("Stock Settings", "stock_uom") or "Nos"


def create_item(row, group):
	code = (row["sku"] or f"PROM-{row['prom_product_id']}")[:NAME_LENGTH]
	name = (row["name"] or code)[:NAME_LENGTH]
	return (
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": name,
				"description": name,
				"item_group": group,
				"stock_uom": uom_for(row["uom"]),
				"is_stock_item": row["is_stock_item"],
				"include_item_in_manufacturing": 0,
				"prom_description": row["description"],
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def link(store, item, prom_id):
	name = frappe.db.get_value("Prom Item", {"prom_store": store, "item_code": item})
	if name:
		frappe.db.set_value("Prom Item", name, "prom_product_id", prom_id)
	else:
		frappe.get_doc(
			{
				"doctype": "Prom Item",
				"prom_store": store,
				"item_code": item,
				"prom_product_id": prom_id,
				"in_feed": 1,
			}
		).insert(ignore_permissions=True)


def set_price(store, item, rate):
	"""The plain selling row of the store's price list in the stock UOM, or the one without a UOM."""
	uom = frappe.db.get_value("Item", item, "stock_uom")
	name = frappe.db.get_value(
		"Item Price",
		{
			"item_code": item,
			"price_list": store.price_list,
			"uom": ("in", (uom, "", None)),
			"customer": ("is", "not set"),
			"batch_no": ("is", "not set"),
		},
		order_by="uom desc",
	)
	if name:
		frappe.db.set_value("Item Price", name, "price_list_rate", rate)
	else:
		frappe.get_doc(
			{
				"doctype": "Item Price",
				"item_code": item,
				"price_list": store.price_list,
				"uom": uom,
				"price_list_rate": rate,
			}
		).insert(ignore_permissions=True)


def rule_title(store, item):
	return f"Prom {store}: {item}"


def set_wholesale(store, item, grid, currency):
	"""The quantity prices of the product as selling Pricing Rules of the store's price list; the rules this import
	made before for the item are replaced."""
	title = rule_title(store.name, item)
	for name in frappe.get_all(
		"Pricing Rule", filters={"title": title, "for_price_list": store.price_list}, pluck="name"
	):
		frappe.delete_doc("Pricing Rule", name, ignore_permissions=True, force=True)
	for min_qty, rate in grid:
		frappe.get_doc(
			{
				"doctype": "Pricing Rule",
				"title": title,
				"apply_on": "Item Code",
				"price_or_product_discount": "Price",
				"items": [{"item_code": item}],
				"selling": 1,
				"min_qty": min_qty,
				"rate_or_discount": "Rate",
				"rate": rate,
				"for_price_list": store.price_list,
				"company": store.company,
				"currency": currency,
				"valid_from": nowdate(),
			}
		).insert(ignore_permissions=True)


def import_catalog(store, language, rename, prices, stock_warehouse):
	summary = {"linked": 0, "created": 0, "renamed": 0, "skipped": 0, "unpriced": 0, "reconciliation": None}
	client = frappe_glue.client_for(store)
	groups = import_groups(catalog.group_rows(list(client.groups()), language), rename, summary)
	frappe.db.commit()
	default_group = frappe.db.get_single_value("Stock Settings", "item_group") or root_group()
	currency = frappe.db.get_value("Price List", store.price_list, "currency")
	stock_rows = []
	for product in client.products():
		row = catalog.product_row(product, language)
		frappe.db.savepoint(SAVEPOINT)
		try:
			item = find_item(store.name, row)
			if item:
				summary["linked"] += 1
				if rename and row["name"] and frappe.db.get_value("Item", item, "item_name") != row["name"]:
					frappe.db.set_value("Item", item, "item_name", row["name"][:NAME_LENGTH])
					summary["renamed"] += 1
			else:
				item = create_item(row, groups.get(row["group_id"]) or default_group)
				summary["created"] += 1
			link(store.name, item, row["prom_product_id"])
			if prices and row["currency"] != currency:
				summary["unpriced"] += 1
			elif prices:
				if row["price"]:
					set_price(store, item, row["price"])
				set_wholesale(store, item, row["wholesale"], currency)
			if (
				stock_warehouse
				and row["quantity"] is not None
				and frappe.db.get_value("Item", item, "is_stock_item")
			):
				stock_rows.append(
					{"item_code": item, "warehouse": stock_warehouse, "qty": max(0, row["quantity"])}
				)
		except Exception as error:  # noqa: BLE001 - one bad product must not stop the import
			frappe.db.rollback(save_point=SAVEPOINT)
			summary["skipped"] += 1
			frappe_glue.log(
				store.name,
				_("Product {0} was not imported: {1}").format(
					row["prom_product_id"], frappe_glue.error_text(error)
				),
				"/products/list",
			)
		frappe.db.commit()
	if stock_rows:
		summary["reconciliation"] = draft_reconciliation(store, stock_rows)
	return summary


def draft_reconciliation(store, rows):
	"""One draft Stock Reconciliation with the Prom stock; the staff check and submit it (never the app). A company
	without any stock yet gets an opening entry against its temporary opening account, as ERPNext requires."""
	values = {"doctype": "Stock Reconciliation", "company": store.company, "purpose": "Stock Reconciliation"}
	if not frappe.db.exists("Stock Ledger Entry", {"company": store.company, "is_cancelled": 0}):
		values["purpose"] = "Opening Stock"
		values["expense_account"] = frappe.db.get_value(
			"Account", {"is_group": 0, "company": store.company, "account_type": "Temporary"}
		)
	doc = frappe.get_doc({**values, "items": rows})
	frappe.db.savepoint(SAVEPOINT)
	try:
		doc.insert(ignore_permissions=True)
	except Exception as error:  # noqa: BLE001 - the import result stays; the reason is logged
		frappe.db.rollback(save_point=SAVEPOINT)
		frappe_glue.log(
			store.name,
			_("The draft Stock Reconciliation was not made: {0}").format(frappe_glue.error_text(error)),
		)
		return None
	frappe.db.commit()
	return doc.name
