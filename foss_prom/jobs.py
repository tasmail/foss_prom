"""The scheduled jobs: one background job per enabled store; nothing runs while no store is enabled."""

import frappe

from foss_prom import frappe_glue


def _stores(flag):
	return frappe.get_all("Prom Store", filters={"enabled": 1, flag: 1}, pluck="name")


def import_orders():
	for store in _stores("import_orders"):
		frappe_glue.enqueue_store("foss_prom.orders.import_store", store)


def push_stock():
	for store in _stores("push_stock"):
		frappe_glue.enqueue_store("foss_prom.stock.push_store", store)
