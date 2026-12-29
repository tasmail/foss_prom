import frappe
import pytest

from foss_prom import items
from tests.integration.conftest import ITEMS, STORE, make_store, make_user


def test_the_list_action_links_items_once():
	make_store()
	assert items.add_items(STORE, '["PROM-TEST-1", "PROM-TEST-2", "NO-SUCH-ITEM"]') == 2
	assert items.add_items(STORE, [ITEMS[0], ITEMS[2]]) == 1
	assert frappe.db.count("Prom Item", {"prom_store": STORE}) == 3


def test_an_item_manager_may_link_items_but_not_read_the_store():
	make_store()
	frappe.set_user(make_user("prom-items@example.com", ["Item Manager", "Stock User"]))
	assert items.add_items(STORE, [ITEMS[0]]) == 1
	assert not frappe.has_permission("Prom Store", "read")
	from frappe.desk.search import search_link

	assert STORE in [row["value"] for row in search_link("Prom Store", "Prom Test")]
	frappe.set_user("Administrator")
	frappe.set_user(make_user("prom-nobody@example.com", ["Sales User"]))
	with pytest.raises(frappe.PermissionError):
		items.add_items(STORE, [ITEMS[1]])


def test_a_prom_product_is_linked_once_per_store():
	make_store()
	frappe.get_doc(
		{"doctype": "Prom Item", "prom_store": STORE, "item_code": ITEMS[0], "prom_product_id": "1"}
	).insert()
	with pytest.raises(frappe.ValidationError):
		frappe.get_doc(
			{"doctype": "Prom Item", "prom_store": STORE, "item_code": ITEMS[1], "prom_product_id": "1"}
		).insert()
	with pytest.raises(frappe.ValidationError):
		frappe.get_doc({"doctype": "Prom Item", "prom_store": STORE, "item_code": ITEMS[0]}).insert()
