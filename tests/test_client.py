import json

import pytest

from foss_prom.prom_api import client as client_module
from foss_prom.prom_api.client import AUTH_MESSAGE, RETRY_MESSAGE, Client, PromError
from tests.fakes import FAKE_TOKEN, FakeTransport, first_page, fixture


def make(answers):
	transport = FakeTransport(answers)
	return Client(FAKE_TOKEN, transport=transport), transport


def test_the_token_goes_in_the_bearer_header_only():
	client, transport = make({"GET /order_status_options/list": fixture("order_status_options")})
	statuses = client.order_statuses()
	assert [s["name"] for s in statuses][:2] == ["pending", "received"]
	request = transport.requests[0]
	assert request["headers"]["Authorization"] == f"Bearer {FAKE_TOKEN}"
	assert FAKE_TOKEN not in json.dumps(request["params"]) and request["timeout"] == 10
	assert FAKE_TOKEN not in repr(client)


def orders(count):
	return [{"id": 1000 + n} for n in range(count)]


def test_paging_asks_for_the_smallest_id_minus_one_because_last_id_is_inclusive():
	client, transport = make({"GET /orders/list": first_page("orders", orders(250))})
	ids = [row["id"] for row in client.orders(status="pending")]
	assert len(ids) == 250 and len(set(ids)) == 250 and ids[0] == 1249 and ids[-1] == 1000
	calls = transport.calls("GET /orders/list")
	assert [c["params"].get("last_id") for c in calls] == [None, "1149", "1049", "999"]
	assert all(c["params"]["limit"] == "100" and c["params"]["status"] == "pending" for c in calls)
	assert all("sort_dir" not in c["params"] for c in calls)


def test_a_page_shorter_than_the_limit_does_not_end_the_list():
	capped = first_page("orders", orders(50))
	client, transport = make(
		{"GET /orders/list": lambda params, body: capped({**params, "limit": "20"}, body)}  # Prom's own cap
	)
	assert [row["id"] for row in client.orders()] == list(range(1049, 999, -1))
	assert [c["params"].get("last_id") for c in transport.calls("GET /orders/list")] == [
		None,
		"1029",
		"1009",
		"999",
	]


def test_paging_stops_when_the_server_ignores_last_id():
	full = {"orders": orders(100)}
	client, transport = make({"GET /orders/list": lambda params, body: (200, full)})
	assert len(list(client.orders())) == 100  # the repeated page is not taken twice
	assert len(transport.calls("GET /orders/list")) == 2


def test_none_parameters_are_not_sent():
	client, transport = make({"GET /orders/list": {"orders": []}})
	list(client.orders(date_from=None, last_modified_from="2026-12-28T10:00:00"))
	assert transport.requests[0]["params"] == {"limit": "100", "last_modified_from": "2026-12-28T10:00:00"}


def test_set_status_and_edit_send_json_bodies():
	client, transport = make(
		{
			"POST /orders/set_status": fixture("orders_set_status"),
			"POST /products/edit": fixture("products_edit"),
		}
	)
	assert client.set_order_status(["900000101"], "received")["processed_ids"] == [900000101]
	assert transport.requests[0]["body"] == {"status": "received", "ids": [900000101]}
	assert transport.requests[0]["headers"]["Content-Type"] == "application/json"
	client.edit_products(iter([{"id": 1, "presence": "available"}]))
	assert transport.requests[1]["body"] == [{"id": 1, "presence": "available"}]


@pytest.mark.parametrize("status", [401, 403])
def test_a_refused_token_has_a_plain_message(status):
	client, _ = make({"GET /order_status_options/list": (status, {"error": "Unauthorized"})})
	with pytest.raises(PromError) as caught:
		client.order_statuses()
	assert caught.value.message == AUTH_MESSAGE and caught.value.status == status
	assert caught.value.path == "/order_status_options/list"


def test_prom_error_text_is_shown_as_it_is():
	client, _ = make({"GET /orders/list": (400, fixture("error"))})
	with pytest.raises(PromError) as caught:
		list(client.orders())
	assert caught.value.message == "Неправильний запит" and not caught.value.retry


def test_an_error_field_in_a_200_answer_is_an_error():
	client, _ = make({"GET /groups/list": fixture("error")})
	with pytest.raises(PromError, match="Неправильний запит"):
		list(client.groups())


@pytest.mark.parametrize(
	"answer", [(500, {"error": "boom"}), (502, None), (200, None), (200, ["x"]), (404, None)]
)
def test_server_failures_ask_to_retry(answer):
	client, _ = make({"GET /products/list": answer})
	with pytest.raises(PromError) as caught:
		list(client.products())
	assert caught.value.message == RETRY_MESSAGE and caught.value.retry


def test_a_4xx_without_text_names_the_status():
	client, _ = make({"GET /groups/list": (422, {})})
	with pytest.raises(PromError, match="HTTP 422"):
		list(client.groups())


class FakeResponse:
	def __init__(self, status, data):
		self.status_code = status
		self._data = data

	def json(self):
		if isinstance(self._data, Exception):
			raise self._data
		return self._data


def test_http_transport_returns_status_and_json(monkeypatch):
	import requests

	seen = {}

	def request(method, url, headers, data, timeout):
		seen.update(method=method, url=url, timeout=timeout)
		return FakeResponse(200, {"ok": 1})

	monkeypatch.setattr(requests, "request", request)
	assert client_module.http_transport("GET", "https://x/api", {}, None, 10) == (200, {"ok": 1})
	assert seen == {"method": "GET", "url": "https://x/api", "timeout": 10}
	monkeypatch.setattr(requests, "request", lambda *a, **k: FakeResponse(502, ValueError("html")))
	assert client_module.http_transport("GET", "https://x/api", {}, None, 10) == (502, None)


def test_a_network_failure_never_quotes_the_request(monkeypatch):
	import requests

	def fail(*args, **kwargs):
		raise requests.ConnectionError(f"cannot connect, headers {kwargs.get('headers')}")

	monkeypatch.setattr(requests, "request", fail)
	client = Client(FAKE_TOKEN)
	with pytest.raises(PromError) as caught:
		client.order_statuses()
	assert caught.value.message == RETRY_MESSAGE and caught.value.__cause__ is None
	assert FAKE_TOKEN not in str(caught.value) and caught.value.__suppress_context__
