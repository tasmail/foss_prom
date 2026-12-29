"""The custom fields of the app and the UTM records of Prom orders, as plain data (no Frappe import)."""

from foss_prom.prom_api.orders import PAYMENT_STATUSES, UNKNOWN_PAYMENT, UTM_MEDIUMS, UTM_SOURCE

PAYMENT_OPTIONS = "\n".join([UNKNOWN_PAYMENT, *PAYMENT_STATUSES.values()])


def _result(fieldname, label, fieldtype="Data", **extra):
	"""A field the app writes: read-only and never copied to a new or amended document."""
	return {
		"fieldname": fieldname,
		"fieldtype": fieldtype,
		"label": label,
		"read_only": 1,
		"no_copy": 1,
		**extra,
	}


def custom_fields():
	return {
		"Item": [
			{
				"fieldname": "prom_description",
				"fieldtype": "Text Editor",
				"label": "Description for Prom",
				"insert_after": "description",
				"description": "The description of the product feed for Prom; when empty, the item's description is used.",
			},
		],
		"Item Group": [
			_result("prom_group_id", "Prom group ID", hidden=1, insert_after="parent_item_group"),
		],
		"Customer": [
			_result("prom_client_id", "Prom client ID", search_index=1, insert_after="customer_group"),
		],
		"Sales Order": [
			{
				"fieldname": "prom_section",
				"fieldtype": "Section Break",
				"label": "Prom",
				"collapsible": 1,
				"collapsible_depends_on": "prom_total_differs",
				"depends_on": "prom_order_id",
				"insert_after": "po_date",
			},
			_result("prom_store", "Prom Store", "Link", options="Prom Store", insert_after="prom_section"),
			_result("prom_order_id", "Prom order ID", search_index=1, insert_after="prom_store"),
			{"fieldname": "prom_column", "fieldtype": "Column Break", "insert_after": "prom_order_id"},
			_result("prom_status", "Prom status", allow_on_submit=1, insert_after="prom_column"),
			_result(
				"prom_payment_status",
				"Prom payment status",
				"Select",
				options=PAYMENT_OPTIONS,
				allow_on_submit=1,
				in_standard_filter=1,
				insert_after="prom_status",
			),
			_result(
				"prom_total",
				"Total on Prom",
				"Currency",
				options="currency",
				insert_after="prom_payment_status",
			),
			_result(
				"prom_total_differs",
				"The total differs from Prom",
				"Check",
				in_standard_filter=1,
				insert_after="prom_total",
			),
		],
	}


def utm_records():
	"""`(doctype, name)` of the UTM Source and Mediums that imported orders carry."""
	return [("UTM Source", UTM_SOURCE)] + [("UTM Medium", name) for name in UTM_MEDIUMS.values()]
