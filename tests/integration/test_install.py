import frappe

from foss_prom.setup import install
from foss_prom.setup.fields import custom_fields, utm_records


def field_names():
	return {
		(doctype, field["fieldname"])
		for doctype, fields in custom_fields().items()
		for field in fields
		if frappe.db.exists("Custom Field", {"dt": doctype, "fieldname": field["fieldname"]})
	}


def all_fields():
	return {(doctype, field["fieldname"]) for doctype, fields in custom_fields().items() for field in fields}


def test_the_doctypes_fields_records_and_jobs_exist():
	for doctype in ("Prom Store", "Prom Store Status", "Prom Item"):
		assert frappe.db.exists("DocType", doctype)
	assert field_names() == all_fields()
	for doctype, name in utm_records():
		assert frappe.db.exists(doctype, name)
	for method in ("foss_prom.jobs.import_orders", "foss_prom.jobs.push_stock"):
		job = frappe.db.get_value(
			"Scheduled Job Type", {"method": method}, ["frequency", "cron_format"], as_dict=True
		)
		assert job.frequency == "Cron" and job.cron_format in ("*/10 * * * *", "*/15 * * * *")


def test_uninstall_removes_the_fields_and_migrate_brings_them_back():
	install.before_uninstall()
	assert field_names() == set()
	install.after_migrate()
	assert field_names() == all_fields()


def test_the_item_shows_its_prom_links():
	data = frappe.get_meta("Item").get_dashboard_data()
	assert {"label": "Prom", "items": ["Prom Item"]} in data.transactions
