import copy

import frappe
import pytest

from foss_prom import orders
from tests.fakes import fixture
from tests.integration.conftest import (
	ITEMS,
	STORE,
	error_logs,
	link,
	make_store,
	order_answers,
	use_transport,
	warehouse,
)


def prom_orders(store=STORE):
	return frappe.get_all(
		"Sales Order",
		filters={"prom_store": store},
		fields=["name", "prom_order_id", "docstatus", "prom_status", "prom_payment_status", "customer"],
		order_by="prom_order_id",
	)


def setup_links():
	link(ITEMS[1], "800000002")  # matched by the store link; PROM-TEST-1 by SKU, PROM-TEST-3 by SKU


def run():
	return orders.import_store(STORE)


def test_new_orders_become_draft_sales_orders_with_customer_and_contact():
	make_store()
	setup_links()
	transport = use_transport()
	summary = run()
	assert summary == {"created": 2, "updated": 0, "cancelled": 0, "failed": 0}
	listed = transport.calls("GET /orders/list")
	assert [c["params"].get("status") for c in listed] == ["pending", "paid", None]
	assert all(c["params"]["date_from"].startswith("2026-01-01T") for c in listed[:2])
	assert "last_modified_from" in listed[2]["params"]
	first, second = prom_orders()
	assert (first.prom_order_id, first.docstatus, first.prom_status, first.prom_payment_status) == (
		"900000101",
		0,
		"pending",
		"Unknown",
	)
	doc = frappe.get_doc("Sales Order", first.name)
	assert doc.po_no == "900000101" and doc.set_warehouse == warehouse() and doc.ignore_pricing_rule == 1
	assert doc.utm_source == "Prom.ua" and doc.utm_medium == "Portal" and doc.selling_price_list
	assert [(i.item_code, i.qty, i.rate) for i in doc.items] == [("PROM-TEST-1", 2, 1234.5)]
	assert str(doc.transaction_date) == str(doc.delivery_date)
	customer = frappe.get_doc("Customer", first.customer)
	assert customer.customer_name == "Вигаданенко Петро Іванович" and customer.prom_client_id == "700000001"
	contact = frappe.get_all(
		"Dynamic Link",
		filters={"link_doctype": "Customer", "link_name": customer.name, "parenttype": "Contact"},
		pluck="parent",
	)
	contact = frappe.get_doc("Contact", contact[0])
	assert contact.first_name == "Петро" and contact.last_name == "Вигаданенко"
	assert (
		contact.phone_nos[0].phone == "+380000000001"
		and contact.email_ids[0].email_id == "prom-buyer@example.com"
	)
	note = frappe.get_all(
		"Comment", filters={"reference_name": first.name, "comment_type": "Comment"}, pluck="content"
	)
	assert note and "Подзвоніть після 18:00" in note[0] and "Нова Пошта" in note[0]
	paid = frappe.get_doc("Sales Order", second.name)
	assert [(i.item_code, i.rate) for i in paid.items] == [("PROM-TEST-2", 99.9), ("PROM-TEST-3", 10)]
	assert paid.prom_payment_status == "Paid" and paid.utm_medium == "Site"


def test_a_second_run_creates_no_duplicate_and_the_cursor_moves():
	make_store()
	setup_links()
	use_transport()
	run()
	assert frappe.db.get_value("Prom Store", STORE, "orders_cursor")
	assert run()["created"] == 0 and len(prom_orders()) == 2


def test_a_buyer_without_a_prom_id_always_gets_a_new_customer():
	make_store()
	setup_links()
	use_transport()
	frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": "Prom Test Empty Id",
			"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
			"territory": frappe.db.get_value("Territory", {"is_group": 0}),
			"prom_client_id": "",
		}
	).insert()
	run()
	second = prom_orders()[1]
	customer = frappe.get_doc("Customer", second.customer)
	assert customer.customer_name.startswith("Вигадана Олена") and not customer.prom_client_id


def test_a_malformed_email_is_left_out_of_the_contact():
	make_store()
	setup_links()
	data = fixture("orders_list")
	data["orders"][0]["email"] = "not an e-mail"
	use_transport(order_answers(data))
	assert run()["created"] == 2
	customer = prom_orders()[0].customer
	contact = frappe.db.get_value("Dynamic Link", {"link_name": customer, "parenttype": "Contact"}, "parent")
	assert not frappe.get_doc("Contact", contact).email_ids


def test_a_returning_buyer_is_found_by_the_prom_id():
	make_store()
	setup_links()
	data = fixture("orders_list")
	again = copy.deepcopy(data["orders"][0])
	again.update(id=900000103, client_first_name="Інше", client_last_name="Ім'я")
	data["orders"].append(again)
	use_transport(order_answers(data))
	run()
	first, _, third = prom_orders()
	assert first.customer == third.customer


def test_an_unknown_product_is_logged_and_retried_without_creating_the_order():
	make_store()
	data = fixture("orders_list")
	data["orders"][1]["products"][0]["external_id"] = "NO-SUCH-ITEM"  # and no store link yet
	use_transport(order_answers(data))
	summary = run()
	assert summary["created"] == 1 and summary["failed"] == 1
	assert [o.prom_order_id for o in prom_orders()] == ["900000101"]
	log = error_logs()[0]
	assert log.method == f"Prom {STORE}: order 900000102" and "Вигаданий товар два" in log.error
	assert "+380" not in log.error and "@" not in log.error
	run()
	assert len([e for e in error_logs() if e.method.endswith("900000102")]) == 1  # once a day
	setup_links()
	use_transport(order_answers(data))
	assert run()["created"] == 1


def test_changes_update_statuses_and_a_prom_cancellation_cancels_the_submitted_order():
	make_store()
	setup_links()
	use_transport()
	run()
	first, second = prom_orders()
	frappe.get_doc("Sales Order", first.name).submit()
	use_transport(order_answers(changed=fixture("orders_changed")))
	summary = run()
	assert summary["updated"] == 2 and summary["cancelled"] == 1
	first, second = prom_orders()
	assert (first.docstatus, first.prom_status) == (2, "canceled")
	assert (second.docstatus, second.prom_status, second.prom_payment_status) == (0, "cancelled", "Refunded")


def test_a_failed_cancellation_is_logged_and_commented(monkeypatch):
	make_store()
	setup_links()
	use_transport()
	run()
	first = prom_orders()[0]
	frappe.get_doc("Sales Order", first.name).submit()

	def refuse(self, *args, **kwargs):
		frappe.throw("Cancel the Delivery Note first")

	from erpnext.selling.doctype.sales_order.sales_order import SalesOrder

	monkeypatch.setattr(SalesOrder, "cancel", refuse)
	use_transport(order_answers(changed=fixture("orders_changed")))
	run()
	first = prom_orders()[0]
	assert first.docstatus == 1 and first.prom_status == "canceled"
	comments = frappe.get_all("Comment", filters={"reference_name": first.name}, pluck="content")
	assert any("could not be cancelled" in c and "Delivery Note" in c for c in comments)


def test_a_prom_failure_keeps_the_cursor():
	make_store()
	use_transport({"GET /orders/list": (500, None)})
	run()
	assert not frappe.db.get_value("Prom Store", STORE, "orders_cursor")
	assert "does not answer" in error_logs()[0].error


def test_a_disabled_store_does_nothing():
	make_store(enabled=0)
	transport = use_transport()
	assert run() is None and transport.requests == []


def test_submit_sends_received_after_the_commit(monkeypatch):
	make_store()
	setup_links()
	use_transport()
	run()
	started = []
	monkeypatch.setattr(frappe, "enqueue", lambda method, **kwargs: started.append((method, kwargs)))
	first = prom_orders()[0]
	frappe.get_doc("Sales Order", first.name).submit()
	assert started == [
		(
			"foss_prom.orders.send_received",
			{"queue": "short", "enqueue_after_commit": True, "store": STORE, "order_id": "900000101"},
		)
	]
	transport = use_transport()
	orders.send_received(STORE, "900000101")
	assert transport.calls("POST /orders/set_status")[0]["body"] == {"status": "received", "ids": [900000101]}
	orders.send_received(STORE, "900000102")  # not in processed_ids
	assert error_logs()[0].method == f"Prom {STORE}: order 900000102"


def test_a_second_open_order_for_the_same_prom_order_is_refused():
	make_store()
	setup_links()
	use_transport()
	run()
	first = frappe.get_doc("Sales Order", prom_orders()[0].name)
	copy_doc = frappe.copy_doc(first)
	copy_doc.prom_store, copy_doc.prom_order_id, copy_doc.po_no = STORE, "900000101", "another"
	with pytest.raises(frappe.ValidationError, match="already in Sales Order"):
		copy_doc.insert()


def test_nova_poshta_fields_with_the_nova_poshta_app():
	if "foss_nova_poshta" not in frappe.get_installed_apps():
		pytest.skip("the Nova Poshta Delivery app is not installed on this site")
	from tests.integration.nova_poshta import make_branch, make_rule

	rule = make_rule()
	make_branch()
	make_store(np_shipping_rule=rule)
	setup_links()
	use_transport()
	run()
	doc = frappe.get_doc("Sales Order", prom_orders()[0].name)
	assert doc.shipping_rule == rule and doc.np_service_type == "To branch"
	assert doc.np_branch == "00000000-0000-4000-8000-000000000201" and doc.np_city
	assert doc.np_recipient_name == "Вигаданенко Петро" and doc.np_recipient_phone == "380000000001"
	assert doc.np_cod == 1
	other = frappe.get_doc("Sales Order", prom_orders()[1].name)
	assert not other.shipping_rule and not other.np_service_type
