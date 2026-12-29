"""The thin Frappe side of the client: the token, the transport, background jobs and the Error Log."""

import frappe
from frappe import _
from frappe.utils import add_days, now_datetime, strip_html

from foss_prom.prom_api.client import Client, PromError, http_transport

# Tests put a fake transport here; production uses HTTP.
TRANSPORT_FLAG = "prom_transport"
LOG_TITLE = "Prom"


def transport():
	return frappe.flags.get(TRANSPORT_FLAG) or http_transport


def client_for(store):
	"""A client with the token of `store`, read on the server only."""
	token = store.get_password("api_token", raise_exception=False)
	if not token:
		frappe.throw(_("Enter the API token in Prom Store {0}.").format(store.name))
	return Client(token, transport=transport())


def require_enabled(store):
	if not store.enabled:
		frappe.throw(_("Prom Store {0} is not enabled.").format(store.name))


def throw(error: PromError):
	"""Show a Prom error in the user's language; the text never holds the token."""
	frappe.throw(_(error.message), title=_("Prom"))


def enqueue_store(method, store, **kwargs):
	"""One background job per store and kind: a job already waiting or running for the store is not started twice."""
	frappe.enqueue(
		method,
		queue="long",
		timeout=3600,
		job_id=f"{method}::{store}",
		deduplicate=True,
		store=store,
		**kwargs,
	)


def log(store, text, path=None, status=None, order_id=None, once_a_day=False):
	"""An Error Log entry with the store, the call, the HTTP status, Prom's or ERPNext's text and an order id: no
	request, no answer, no personal data. With `once_a_day`, the same title is written at most once a day (an order
	that fails is retried every 10 minutes)."""
	title = f"{LOG_TITLE} {store}" + (f": order {order_id}" if order_id else "")
	if once_a_day and frappe.db.exists(
		"Error Log", {"method": title, "creation": (">", add_days(now_datetime(), -1))}
	):
		return
	lines = [f"Store: {store}"]
	if path:
		lines.append(f"Call: {path}")
	if status:
		lines.append(f"HTTP status: {status}")
	if order_id:
		lines.append(f"Prom order: {order_id}")
	lines.append(strip_html(str(text)))
	frappe.log_error(
		title=title, message="\n".join(lines), reference_doctype="Prom Store", reference_name=store
	)


def log_prom_error(store, error: PromError, order_id=None, once_a_day=False):
	log(store, error.message, error.path, error.status, order_id, once_a_day)


def error_text(exception):
	"""The message of an exception raised while writing documents (ERPNext's validation text), without HTML."""
	return strip_html(str(exception)) or type(exception).__name__
