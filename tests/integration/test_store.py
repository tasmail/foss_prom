import json

import frappe
import pytest

from foss_prom.prom.doctype.prom_store import prom_store
from tests.fakes import FAKE_TOKEN
from tests.integration.conftest import COMPANY, STORE, make_store, make_user, use_transport


def test_a_new_store_gets_a_random_feed_key_and_neither_secret_reaches_the_browser():
	store = make_store()
	key = store.get_password("feed_key")
	assert len(key) >= 24 and key != make_store().get_password("feed_key")
	from frappe.desk.form.load import getdoc

	getdoc("Prom Store", STORE)
	sent = json.dumps(frappe.response.docs, default=str)
	assert FAKE_TOKEN not in sent and frappe.get_doc("Prom Store", STORE).get_password("feed_key") not in sent
	assert "feed_url" not in frappe.get_meta("Prom Store").get_valid_columns()


def test_the_feed_url_is_built_on_request_and_renewing_changes_the_key():
	make_store()
	url = prom_store.feed_url(STORE)
	assert "/api/method/foss_prom.feed.products?store=Prom+Test+Store&key=" in url
	renewed = prom_store.renew_feed_key(STORE)
	assert renewed != url and renewed.split("key=")[1] == frappe.get_doc("Prom Store", STORE).get_password(
		"feed_key"
	)


def test_only_a_system_manager_acts_on_a_store():
	make_store()
	frappe.set_user(make_user("prom-sales@example.com", ["Sales Manager", "Item Manager"]))
	for method in (prom_store.feed_url, prom_store.test_connection, prom_store.renew_feed_key):
		with pytest.raises(frappe.PermissionError):
			method(STORE)
	assert not frappe.has_permission("Prom Store", "read")


def test_test_connection_answers_yes_or_prom_text():
	make_store()
	use_transport()
	assert prom_store.test_connection(STORE)["ok"] == 1
	use_transport({"GET /order_status_options/list": (401, {"error": "Unauthorized"})})
	result = prom_store.test_connection(STORE)
	assert result["ok"] == 0 and "token" in result["message"]


def test_statuses_are_loaded_with_the_defaults_ticked_and_ticks_kept():
	make_store()
	use_transport()
	assert prom_store.load_statuses(STORE) == 6
	ticks = {r.status: r.get("import") for r in frappe.get_doc("Prom Store", STORE).statuses}
	assert ticks["pending"] == 1 and ticks["paid"] == 1 and ticks["received"] == 0
	store = frappe.get_doc("Prom Store", STORE)
	for row in store.statuses:
		row.set("import", 1 if row.status == "custom-90001" else 0)
	store.save()
	prom_store.load_statuses(STORE)
	ticks = {r.status: r.get("import") for r in frappe.get_doc("Prom Store", STORE).statuses}
	assert ticks["custom-90001"] == 1 and ticks["pending"] == 0


def test_buttons_that_start_work_need_an_enabled_store(monkeypatch):
	make_store(enabled=0)
	with pytest.raises(frappe.ValidationError):
		prom_store.import_orders_now(STORE)
	store = frappe.get_doc("Prom Store", STORE)
	store.enabled = 1
	store.save()
	started = []
	monkeypatch.setattr(frappe, "enqueue", lambda method, **kwargs: started.append((method, kwargs)))
	prom_store.import_orders_now(STORE)
	prom_store.push_stock_now(STORE)
	assert [m for m, _ in started] == ["foss_prom.orders.import_store", "foss_prom.stock.push_store"]
	assert (
		started[0][1]["job_id"] == f"foss_prom.orders.import_store::{STORE}" and started[0][1]["deduplicate"]
	)


def test_the_warehouse_must_belong_to_the_company():
	other = frappe.db.get_value("Warehouse", {"company": ("!=", COMPANY), "is_group": 0})
	with pytest.raises(frappe.ValidationError, match="does not belong"):
		make_store(warehouse=other)


def test_the_jobs_start_one_job_per_enabled_store(monkeypatch):
	from foss_prom import jobs

	make_store(push_stock=0)
	started = []
	monkeypatch.setattr(frappe, "enqueue", lambda method, **kwargs: started.append((method, kwargs["store"])))
	jobs.import_orders()
	jobs.push_stock()
	assert started == [("foss_prom.orders.import_store", STORE)]
	frappe.db.set_value("Prom Store", STORE, "enabled", 0)
	jobs.import_orders()
	assert len(started) == 1


def test_a_new_store_imports_only_orders_from_now_on():
	store = make_store(orders_from=None)
	assert (
		store.orders_from
		and frappe.utils.time_diff_in_seconds(frappe.utils.now_datetime(), store.orders_from) < 60
	)
