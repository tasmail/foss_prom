"""Stock, prices and wholesale prices of a store's items (shared by the push and the feed), and the 15-minute push."""

import frappe
from frappe import _
from frappe.query_builder.functions import Sum
from frappe.utils import nowdate

from foss_prom import frappe_glue
from foss_prom.prom_api import catalog
from foss_prom.prom_api.client import PromError

EDIT_PATH = "/products/edit"


def warehouses(warehouse):
	"""The store warehouse, with its children when it is a group."""
	lft, rgt = frappe.db.get_value("Warehouse", warehouse, ["lft", "rgt"])
	return frappe.get_all("Warehouse", filters={"lft": (">=", lft), "rgt": ("<=", rgt)}, pluck="name")


def quantities(item_codes, warehouse):
	"""`{item_code: actual minus reserved, at least 0}` in the store warehouse."""
	if not item_codes:
		return {}
	bin = frappe.qb.DocType("Bin")
	rows = (
		frappe.qb.from_(bin)
		.select(bin.item_code, Sum(bin.actual_qty), Sum(bin.reserved_qty))
		.where(bin.item_code.isin(list(item_codes)) & bin.warehouse.isin(warehouses(warehouse)))
		.groupby(bin.item_code)
	).run()
	return {code: catalog.available_qty(actual, reserved) for code, actual, reserved in rows}


def _valid_today(table, today):
	return (table.valid_from.isnull() | (table.valid_from <= today)) & (
		table.valid_upto.isnull() | (table.valid_upto >= today)
	)


def prices(item_codes, price_list):
	"""`{item_code: rate}`: the plain selling row of the price list (no customer, no batch, the stock UOM or none,
	valid today); of several, the one valid from the latest date, then the one with the UOM."""
	if not item_codes:
		return {}
	price, item = frappe.qb.DocType("Item Price"), frappe.qb.DocType("Item")
	today = nowdate()
	rows = (
		frappe.qb.from_(price)
		.join(item)
		.on(item.name == price.item_code)
		.select(price.item_code, price.price_list_rate)
		.where(
			price.item_code.isin(list(item_codes))
			& (price.price_list == price_list)
			& ((price.uom == item.stock_uom) | price.uom.isnull() | (price.uom == ""))
			& (price.customer.isnull() | (price.customer == ""))
			& (price.batch_no.isnull() | (price.batch_no == ""))
			& _valid_today(price, today)
		)
		.orderby(price.valid_from)
		.orderby(price.uom)
	).run()
	return {code: rate for code, rate in rows}


def wholesale(item_codes, price_list, company):
	"""`{item_code: [(minimum quantity, rate)]}` from the selling Pricing Rules of the price list that set a rate for
	an item code from a minimum quantity, for anyone (no customer, group or territory), valid today."""
	if not item_codes:
		return {}
	rule, row = frappe.qb.DocType("Pricing Rule"), frappe.qb.DocType("Pricing Rule Item Code")
	today = nowdate()
	rows = (
		frappe.qb.from_(rule)
		.join(row)
		.on(row.parent == rule.name)
		.select(row.item_code, rule.min_qty, rule.rate)
		.where(
			row.item_code.isin(list(item_codes))
			& (row.parenttype == "Pricing Rule")
			& (rule.disable == 0)
			& (rule.selling == 1)
			& (rule.apply_on == "Item Code")
			& (rule.price_or_product_discount == "Price")
			& (rule.rate_or_discount == "Rate")
			& (rule.min_qty > 0)
			& (rule.for_price_list == price_list)
			& (rule.company.isnull() | (rule.company == "") | (rule.company == company))
			& (rule.applicable_for.isnull() | (rule.applicable_for == ""))
			& _valid_today(rule, today)
		)
	).run()
	result = {}
	for code, min_qty, rate in rows:
		result.setdefault(code, []).append((float(min_qty), float(rate)))
	return result


def item_details(item_codes):
	return {
		row.name: row
		for row in frappe.get_all(
			"Item",
			filters={"name": ("in", list(item_codes))},
			fields=["name", "is_stock_item", "disabled"],
		)
	}


def push_rows(store, links):
	"""The `/products/edit` rows of `links` (`{item_code: prom_product_id}`); a disabled Item is not available. The
	edit call has no currency, so the prices of a price list in another currency go only into the feed, which names it."""
	codes = list(links)
	details = item_details(codes)
	qty = quantities(codes, store.warehouse)
	in_prom_currency = frappe.db.get_value("Price List", store.price_list, "currency") == catalog.CURRENCY
	rates = prices(codes, store.price_list) if in_prom_currency else {}
	send_grids = store.push_wholesale and in_prom_currency
	grids = wholesale(codes, store.price_list, store.company) if send_grids else None
	rows = []
	for code, prom_id in links.items():
		item = details.get(code)
		if not item:
			continue
		is_stock = bool(item.is_stock_item) or bool(item.disabled)
		rows.append(
			catalog.push_item(
				prom_id,
				0 if item.disabled else qty.get(code, 0),
				is_stock,
				rates.get(code),
				grids.get(code, []) if grids is not None else None,
				store.mark_in_stock,
			)
		)
	return rows


def push_store(store):
	"""The 15-minute push of one store: every item linked to a Prom product, 100 per call."""
	doc = frappe.get_doc("Prom Store", store)
	if not (doc.enabled and doc.push_stock):
		return None
	found = frappe.get_all(
		"Prom Item",
		filters={"prom_store": doc.name, "prom_product_id": ("is", "set")},
		fields=["item_code", "prom_product_id"],
	)
	if not found:
		return 0
	links, errors, sent = {}, [], 0
	for row in found:
		if catalog.is_prom_id(row.prom_product_id):
			links[row.item_code] = row.prom_product_id
		else:
			text = _("The Prom product ID {0} is not a number.").format(row.prom_product_id)
			errors.append(f"{row.item_code}: {text}")
	client = frappe_glue.client_for(doc)
	for batch in catalog.batches(push_rows(doc, links)):
		try:
			answer = client.edit_products(batch)
		except PromError as error:
			frappe_glue.log_prom_error(doc.name, error, once_a_day=error.retry)
			break
		sent += len(batch)
		errors += catalog.push_errors(answer)
	if errors:
		frappe_glue.log(
			doc.name, _("Some products were not updated on Prom:") + "\n" + "\n".join(errors), EDIT_PATH
		)
	return sent
