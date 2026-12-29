const PROM_STORE = "foss_prom.prom.doctype.prom_store.prom_store.";

frappe.ui.form.on("Prom Store", {
	setup(frm) {
		const company = () => ({ filters: { company: frm.doc.company } });
		frm.set_query("warehouse", company);
		frm.set_query("taxes_and_charges", company);
		frm.set_query("np_shipping_rule", () => ({
			filters: { company: frm.doc.company, shipping_rule_type: "Selling" },
		}));
		frm.set_query("price_list", () => ({ filters: { selling: 1, enabled: 1 } }));
	},
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		const group = __("Prom");
		const call = (method, args, callback) =>
			frappe.call({
				method: PROM_STORE + method,
				args: { store: frm.doc.name, ...(args || {}) },
				freeze: true,
				callback: (r) => callback && callback(r.message),
			});
		const saved = (action) => () => {
			if (frm.is_dirty()) {
				frappe.msgprint(__("Save the store first."));
				return;
			}
			action();
		};
		frm.add_custom_button(
			__("Test connection"),
			saved(() =>
				call("test_connection", {}, (result) =>
					frappe.msgprint({
						title: __("Prom"),
						message: result.message,
						indicator: result.ok ? "green" : "red",
					})
				)
			),
			group
		);
		frm.add_custom_button(
			__("Load statuses from Prom"),
			saved(() => call("load_statuses", {}, () => frm.reload_doc())),
			group
		);
		frm.add_custom_button(
			__("Import orders now"),
			saved(() => call("import_orders_now", {}, (message) => frappe.show_alert(message))),
			group
		);
		frm.add_custom_button(
			__("Send stock now"),
			saved(() => call("push_stock_now", {}, (message) => frappe.show_alert(message))),
			group
		);
		frm.add_custom_button(__("Import from Prom"), saved(() => import_dialog(frm)), group);
		frm.add_custom_button(
			__("Show feed URL"),
			() => call("feed_url", {}, (url) => show_feed_url(url)),
			group
		);
		frm.add_custom_button(
			__("Renew feed key"),
			() =>
				frappe.confirm(
					__("The current feed URL stops working at once; put the new one into the Prom cabinet. Renew?"),
					() => call("renew_feed_key", {}, (url) => show_feed_url(url))
				),
			group
		);
	},
});

function show_feed_url(url) {
	const dialog = new frappe.ui.Dialog({
		title: __("Feed URL"),
		fields: [
			{
				fieldtype: "HTML",
				fieldname: "help",
				options: `<p>${__(
					"Put this address into the Prom cabinet: import of products by link, with regular updates. Keep it private: it opens the product list of this store."
				)}</p>`,
			},
			{ fieldtype: "Small Text", fieldname: "url", label: __("Feed URL"), read_only: 1 },
		],
	});
	dialog.set_value("url", url);
	dialog.show();
}

function import_dialog(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Import from Prom"),
		fields: [
			{
				fieldtype: "HTML",
				fieldname: "help",
				options: `<p>${__(
					"Reads every group and product of the Prom cabinet: groups become Item Groups, products are linked to Items by Prom ID, external ID, SKU or name, missing ones are created, and every product is linked to this store."
				)}</p>`,
			},
			{
				fieldtype: "Select",
				fieldname: "language",
				label: __("Language of the names"),
				options: [
					{ value: "uk", label: __("Ukrainian") },
					{ value: "ru", label: __("Russian") },
				],
				default: "uk",
				reqd: 1,
			},
			{
				fieldtype: "Check",
				fieldname: "rename",
				label: __("Rename linked items and groups as on Prom"),
			},
			{
				fieldtype: "Check",
				fieldname: "prices",
				label: __("Create Item Prices and wholesale Pricing Rules"),
				description: __(
					"Prices go into the store's price list. A separate price list for Prom is expected: the wholesale Pricing Rules apply to every selling document that uses it."
				),
			},
			{
				fieldtype: "Link",
				fieldname: "stock_warehouse",
				label: __("Propose the Prom stock for warehouse"),
				options: "Warehouse",
				get_query: () => ({ filters: { company: frm.doc.company, is_group: 0 } }),
				description: __(
					"Optional. The Prom stock goes into one draft Stock Reconciliation, which you check and submit yourself."
				),
			},
		],
		primary_action_label: __("Import"),
		primary_action(values) {
			dialog.hide();
			frappe.call({
				method: "foss_prom.catalog_import.start",
				args: { store: frm.doc.name, ...values },
				freeze: true,
				callback: (r) => frappe.show_alert(r.message),
			});
		},
	});
	dialog.show();
}
