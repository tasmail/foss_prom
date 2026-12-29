from datetime import datetime

import pytest

from foss_prom.prom_api import orders as prom
from tests.fakes import fixture

TZ = "Europe/Kyiv"


def np_order():
	return fixture("orders_list")["orders"][0]


def site_order():
	return fixture("orders_list")["orders"][1]


@pytest.mark.parametrize(
	"text, value",
	[
		("1 234,50 грн", 1234.5),
		("1 234,50 грн", 1234.5),
		("99,90 грн", 99.9),
		("10 грн", 10.0),
		("1234.5", 1234.5),
		("1,234.50 UAH", 1234.5),
		("1.234,50", 1234.5),
		("1 234 567", 1234567.0),
		("1 234,50 грн.", 1234.5),
		("1 234 грн.", 1234.0),
		("1.234,50 грн.", 1234.5),
		(15, 15.0),
		(2.5, 2.5),
	],
)
def test_prices_are_read_from_text(text, value):
	assert prom.parse_price(text) == value


@pytest.mark.parametrize("text", ["", None, "грн", "безкоштовно"])
def test_a_price_without_a_number_is_refused(text):
	with pytest.raises(ValueError):
		prom.parse_price(text)


def test_both_spellings_of_cancelled_are_accepted():
	assert prom.is_cancelled("cancelled") and prom.is_cancelled("canceled") and prom.is_cancelled("CANCELED")
	assert not prom.is_cancelled("pending") and not prom.is_cancelled(None)


def test_payment_statuses():
	assert prom.payment_status(site_order()) == "Paid"
	assert prom.payment_status(np_order()) == "Unknown"
	for status, label in [
		("unpaid", "Unpaid"),
		("refunded", "Refunded"),
		("paid_out", "Paid out"),
		("x", "Unknown"),
	]:
		assert prom.payment_status({"payment_data": {"status": status}}) == label


def test_sources_become_utm_mediums():
	assert prom.utm_medium(np_order()) == "Portal" and prom.utm_medium(site_order()) == "Site"
	assert prom.utm_medium({"source": "mobile_app"}) == "Mobile" and prom.utm_medium({}) is None


def test_times_go_to_the_site_zone_and_back_to_naive_utc():
	assert prom.to_local("2026-12-28T21:30:00.000000+00:00", TZ) == datetime(2026, 12, 28, 23, 30)
	assert prom.to_local("2026-12-28T21:30:00Z", TZ) == datetime(2026, 12, 28, 23, 30)
	assert prom.to_local("2026-12-28T21:30:00", TZ) == datetime(2026, 12, 28, 23, 30)
	assert prom.to_prom(datetime(2026, 12, 28, 23, 30, 5), TZ) == "2026-12-28T21:30:05"
	assert prom.to_prom(datetime(2026, 7, 1, 12, 0), TZ) == "2026-07-01T09:00:00"


def test_order_values_use_the_local_date():
	values = prom.order_values(np_order(), TZ)
	assert values == {
		"po_no": "900000101",
		"prom_order_id": "900000101",
		"transaction_date": "2026-12-28",
		"delivery_date": "2026-12-28",
		"prom_status": "pending",
		"prom_payment_status": "Unknown",
		"prom_total": 2469.0,
		"utm_source": "Prom.ua",
		"utm_medium": "Portal",
	}
	late = dict(np_order(), date_created="2026-12-28T22:30:00+00:00")
	assert prom.order_values(late, TZ)["transaction_date"] == "2026-12-29"


def test_buyer_names_and_ids():
	assert prom.customer_name(np_order()) == "Вигаданенко Петро Іванович"
	assert prom.customer_name(site_order()) == "Вигадана Олена"
	assert prom.customer_name({"id": 5, "phone": " +380000000003 "}) == "+380000000003"
	assert prom.customer_name({"id": 5}) == "Prom 5"
	assert prom.client_id(np_order()) == "700000001"
	assert prom.client_id(site_order()) == "" and prom.client_id({"client_id": None}) == ""


def test_lines_keep_the_three_keys_quantity_and_rate():
	assert prom.lines(site_order()) == [
		{
			"prom_product_id": "800000002",
			"external_id": "PROM-TEST-2",
			"sku": "",
			"name": "Вигаданий товар два",
			"qty": 1.0,
			"rate": 99.9,
		},
		{
			"prom_product_id": "800000099",
			"external_id": "",
			"sku": "PROM-TEST-3",
			"name": "Вигаданий товар три",
			"qty": 3.0,
			"rate": 10.0,
		},
	]
	assert prom.lines({}) == []


def test_the_note_holds_what_has_no_field():
	assert prom.note(np_order()) == [
		("Comment", "Подзвоніть після 18:00"),
		("Delivery", "Нова Пошта"),
		("Address", "Вигадане, Відділення №1"),
		("Payment", 'Післяплата "Нова Пошта"'),
	]
	assert prom.note({"client_notes": "  "}) == []


def branches(ref):
	return {
		"00000000-0000-4000-8000-000000000201": ("00000000-0000-4000-8000-000000000101", False),
		"00000000-0000-4000-8000-000000000301": ("00000000-0000-4000-8000-000000000101", True),
	}.get(ref)


def test_nova_poshta_to_a_branch_with_cash_on_delivery():
	assert prom.nova_poshta_values(np_order(), branches) == {
		"np_service_type": "To branch",
		"np_recipient_name": "Вигаданенко Петро",
		"np_recipient_phone": "380000000001",
		"np_cod": 1,
		"np_branch": "00000000-0000-4000-8000-000000000201",
		"np_city": "00000000-0000-4000-8000-000000000101",
	}


def test_nova_poshta_to_a_parcel_locker_an_unknown_branch_and_the_door():
	order = np_order()
	order["delivery_provider_data"]["recipient_warehouse_id"] = "00000000-0000-4000-8000-000000000301"
	order["payment_option"] = {"id": 3, "name": "Оплата на картку"}
	values = prom.nova_poshta_values(order, branches)
	assert values["np_service_type"] == "To parcel locker" and values["np_cod"] == 0
	order["delivery_provider_data"]["recipient_warehouse_id"] = "00000000-0000-4000-8000-000000000999"
	values = prom.nova_poshta_values(order, branches)
	assert values["np_service_type"] == "To branch" and "np_branch" not in values
	order["delivery_provider_data"]["type"] = "W2D"
	assert prom.nova_poshta_values(order, branches)["np_service_type"] == "To the door"


def test_other_carriers_get_no_nova_poshta_values():
	assert prom.nova_poshta_values(site_order(), branches) is None
	assert prom.nova_poshta_values({"delivery_provider_data": {"provider": "ukrposhta"}}, branches) is None


@pytest.mark.parametrize(
	"name, cod",
	[
		('Післяплата "Нова Пошта"', True),
		("Наложенный платёж", True),
		("Оплата на картку", False),
		("", False),
	],
)
def test_cash_on_delivery_by_the_option_name(name, cod):
	assert prom.is_cash_on_delivery({"payment_option": {"name": name}}) is cod


def test_phone_digits():
	assert prom.phone_digits("+38 (000) 000-00-01") == "380000000001"
	assert prom.phone_digits("0000000001") == "380000000001"
	assert prom.phone_digits(None) == ""
