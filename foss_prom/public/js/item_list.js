// The Item list action "Add to Prom store": links the selected items to a store, in its product feed.
// Another app's `onload` of the Item list keeps working: this one is chained, not replaced.
frappe.listview_settings["Item"] = frappe.listview_settings["Item"] || {};
(function (settings) {
	const previous = settings.onload;
	settings.onload = function (listview) {
		if (previous) {
			previous.call(this, listview);
		}
		if (!frappe.model.can_create("Prom Item")) {
			return;
		}
		listview.page.add_actions_menu_item(__("Add to Prom store"), () => {
			const items = listview.get_checked_items(true);
			if (!items.length) {
				frappe.msgprint(__("Select the items first."));
				return;
			}
			frappe.prompt(
				{
					fieldtype: "Link",
					fieldname: "store",
					label: __("Prom Store"),
					options: "Prom Store",
					reqd: 1,
				},
				(values) =>
					frappe.call({
						method: "foss_prom.items.add_items",
						args: { store: values.store, items },
						freeze: true,
						callback: (r) => {
							frappe.show_alert(__("{0} items added to the store.", [r.message]));
							listview.clear_checked_items();
						},
					}),
				__("Add to Prom store")
			);
		});
	};
})(frappe.listview_settings["Item"]);
