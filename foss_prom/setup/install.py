"""Custom fields and UTM records on install and migrate; the fields are removed on uninstall."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from foss_prom.setup.fields import custom_fields, utm_records


def after_install():
	sync()


def after_migrate():
	sync()


def sync():
	create_custom_fields(custom_fields(), update=True)
	for doctype, name in utm_records():
		if not frappe.db.exists(doctype, name):
			frappe.get_doc({"doctype": doctype, "name": name}).insert(ignore_permissions=True)


def before_uninstall():
	"""The fields go; the documents (Sales Orders, Customers, Items) and the UTM records stay."""
	for doctype, fields in custom_fields().items():
		for field in fields:
			name = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": field["fieldname"]})
			if name:
				frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)
	frappe.clear_cache()
