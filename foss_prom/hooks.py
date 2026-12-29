app_name = "foss_prom"
app_title = "Prom.ua Connector"
app_publisher = "Andrii Tkachenko"
app_description = (
	"Prom.ua Connector: orders, stock, prices and the product feed of a Prom.ua store for ERPNext"
)
app_email = "foss@foss.ua"
app_license = "AGPL-3.0-or-later"

# Not Webshop and not Nova Poshta Delivery: the Nova Poshta part works only when `foss_nova_poshta` is installed.
required_apps = ["erpnext"]

# Each job starts one background job per enabled store and returns at once when no store is enabled.
scheduler_events = {
	"cron": {
		"*/10 * * * *": ["foss_prom.jobs.import_orders"],
		"*/15 * * * *": ["foss_prom.jobs.push_stock"],
	},
}

after_install = "foss_prom.setup.install.after_install"
after_migrate = "foss_prom.setup.install.after_migrate"
before_uninstall = "foss_prom.setup.install.before_uninstall"

doc_events = {
	"Sales Order": {
		"validate": "foss_prom.orders.validate",
		"on_submit": "foss_prom.orders.on_submit",
	},
}

# The list action "Add to Prom store" and the Prom links among the Item's connections.
doctype_list_js = {"Item": "public/js/item_list.js"}
override_doctype_dashboards = {"Item": "foss_prom.items.item_dashboard"}
