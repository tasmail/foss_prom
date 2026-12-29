"""A Prom order as plain Sales Order values: dates, buyer, lines, statuses and the Nova Poshta delivery fields.

This module never imports Frappe; the Frappe side (`foss_prom/orders.py`) looks the values up and writes the documents.
"""

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

# The statuses imported when none is ticked in the store (as the Odoo module did).
DEFAULT_STATUSES = ("pending", "paid")
# The order list spells it `cancelled` in English and `canceled` elsewhere: both are accepted.
CANCELLED = frozenset({"cancelled", "canceled"})
RECEIVED = "received"
# Orders changed a little before the last run are read again, so that a change made during a run is not missed.
OVERLAP = timedelta(minutes=10)

PAYMENT_STATUSES = {"paid": "Paid", "unpaid": "Unpaid", "refunded": "Refunded", "paid_out": "Paid out"}
UNKNOWN_PAYMENT = "Unknown"
UTM_SOURCE = "Prom.ua"
UTM_MEDIUMS = {
	"portal": "Portal",
	"company_site": "Site",
	"company_cabinet": "Cabinet",
	"mobile_app": "Mobile",
	"bigl": "Bigl",
}

# The labels of the order note (translated on the Frappe side).
NOTE_LABELS = ("Comment", "Delivery", "Address", "Payment")

NP_PROVIDER = "nova_poshta"
TO_BRANCH, TO_LOCKER, TO_DOOR = "To branch", "To parcel locker", "To the door"


def parse_price(value):
	"""Prom sends unit prices as text (`"1 234,50 грн"`, NBSP as thousands separator): the number in it."""
	if isinstance(value, (int, float)):
		return float(value)
	text = re.sub(r"[^\d,.\-]", "", str(value or "")).strip(".,")  # the dot of "грн." is not a decimal point
	if not re.search(r"\d", text):
		raise ValueError(f"no price in {value!r}")
	if "," in text and "." in text:
		point = max(text.rfind(","), text.rfind("."))
		text = re.sub(r"[,.]", "", text[:point]) + "." + text[point + 1 :]
	else:
		text = text.replace(",", ".")
		if text.count(".") > 1:
			text = text.replace(".", "", text.count(".") - 1)
	return float(text)


def is_cancelled(status):
	return (status or "").lower() in CANCELLED


def payment_status(order):
	return PAYMENT_STATUSES.get(
		((order.get("payment_data") or {}).get("status") or "").lower(), UNKNOWN_PAYMENT
	)


def utm_medium(order):
	return UTM_MEDIUMS.get(order.get("source") or "")


def parse_time(value):
	"""An ISO-8601 time of Prom (`2015-04-28T12:50:34.588791+00:00`) as an aware datetime; no offset means UTC."""
	moment = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
	return moment if moment.tzinfo else moment.replace(tzinfo=ZoneInfo("UTC"))


def to_local(value, timezone):
	"""A Prom time as a naive datetime in the site's time zone."""
	return parse_time(value).astimezone(ZoneInfo(timezone)).replace(tzinfo=None)


def to_prom(local, timezone):
	"""A naive datetime of the site's time zone as the naive UTC text Prom's filters take (`2015-04-28T12:50:34`)."""
	moment = local.replace(tzinfo=ZoneInfo(timezone)).astimezone(ZoneInfo("UTC"))
	return moment.strftime("%Y-%m-%dT%H:%M:%S")


def client_id(order):
	"""The buyer's Prom id as text, or "" when the order has none (then a new Customer is made, never searched)."""
	value = order.get("client_id")
	return "" if value in (None, "", 0) else str(value)


def names(order):
	return tuple(
		(order.get(key) or "").strip()
		for key in ("client_last_name", "client_first_name", "client_second_name")
	)


def customer_name(order):
	full = " ".join(part for part in names(order) if part)
	return full or (order.get("phone") or "").strip() or f"Prom {order.get('id')}"


def lines(order):
	"""The order lines: the three keys to find the Item (Prom product id, external id, SKU), quantity and unit price."""
	result = []
	for product in order.get("products") or []:
		result.append(
			{
				"prom_product_id": str(product.get("id") or ""),
				"external_id": (product.get("external_id") or "").strip(),
				"sku": (product.get("sku") or "").strip(),
				"name": product.get("name") or "",
				"qty": float(product.get("quantity") or 0),
				"rate": parse_price(product.get("price")),
			}
		)
	return result


def order_values(order, timezone):
	"""The Sales Order header values of a Prom order."""
	created = to_local(order["date_created"], timezone)
	return {
		"po_no": str(order["id"]),
		"prom_order_id": str(order["id"]),
		"transaction_date": created.date().isoformat(),
		"delivery_date": created.date().isoformat(),
		"prom_status": order.get("status") or "",
		"prom_payment_status": payment_status(order),
		"prom_total": parse_price(order["price"]),  # after discounts, without the delivery
		"utm_source": UTM_SOURCE,
		"utm_medium": utm_medium(order),
	}


def note(order):
	"""What the staff need that has no field: the buyer's comment, the delivery and payment chosen, the address."""
	values = (
		order.get("client_notes"),
		(order.get("delivery_option") or {}).get("name"),
		order.get("delivery_address"),
		(order.get("payment_option") or {}).get("name"),
	)
	return [
		(label, str(value).strip())
		for label, value in zip(NOTE_LABELS, values)
		if value and str(value).strip()
	]


def is_cash_on_delivery(order):
	"""A payment option named as Nova Poshta's cash on delivery («Післяплата», «Наложенный платёж»); no fixed id."""
	name = ((order.get("payment_option") or {}).get("name") or "").lower()
	return "післяплат" in name or "наложен" in name


def phone_digits(phone):
	digits = re.sub(r"\D", "", phone or "")
	return "38" + digits if len(digits) == 10 and digits.startswith("0") else digits


def nova_poshta_values(order, branch_lookup):
	"""The `np_` fields of `foss_nova_poshta` for an order delivered by Nova Poshta, else None.

	`branch_lookup(ref)` answers `(city, is_parcel_locker)` for a branch of the Nova Poshta directory, or None.
	"""
	data = order.get("delivery_provider_data") or {}
	if data.get("provider") != NP_PROVIDER:
		return None
	to_door = (data.get("type") or "").endswith("2D")
	values = {
		"np_service_type": TO_DOOR if to_door else TO_BRANCH,
		"np_recipient_name": " ".join(part for part in names(order)[:2] if part),
		"np_recipient_phone": phone_digits(order.get("phone")),
		"np_cod": 1 if is_cash_on_delivery(order) else 0,
	}
	ref = data.get("recipient_warehouse_id")
	branch = branch_lookup(ref) if ref and not to_door else None
	if branch:
		city, is_locker = branch
		values.update({"np_branch": ref, "np_city": city})
		if is_locker:
			values["np_service_type"] = TO_LOCKER
	return values
