"""The Prom.ua public API client: JSON over HTTPS, a Bearer token, an injectable transport, a timeout on every call.

This module never imports Frappe. The token is sent in the `Authorization` header only; it never appears in an error, a
log line, a URL or the `repr` of the client.
"""

import json
from urllib.parse import urlencode

API_URL = "https://my.prom.ua/api/v1"
TIMEOUT = 10  # seconds
PAGE = 100  # rows per list call and items per edit call; Prom documents no limit, the Odoo module used 100

RETRY_MESSAGE = "Prom does not answer now. Nothing was changed; try again in a few minutes."
AUTH_MESSAGE = (
	"Prom refused the API token. Check the token, its access rights and its expiry date in the Prom cabinet."
)


class PromError(Exception):
	"""An error to show as it is: Prom's own `error` text or one of our plain texts. Never holds the token."""

	def __init__(self, message, status=None, path=None, retry=False):
		super().__init__(message)
		self.message = message
		self.status = status
		self.path = path
		self.retry = retry


def http_transport(method, url, headers, body, timeout):
	"""Send one request and return `(HTTP status, decoded JSON or None)`; a network failure asks the user to retry."""
	import requests

	try:
		response = requests.request(method, url, headers=headers, data=body, timeout=timeout)
	except requests.RequestException:
		# No text of the network library: it may quote the request.
		raise PromError(RETRY_MESSAGE, retry=True) from None
	try:
		return response.status_code, response.json()
	except ValueError:
		return response.status_code, None


class Client:
	def __init__(self, token, transport=None, url=API_URL, timeout=TIMEOUT):
		self._token = token or ""
		self._transport = transport or http_transport
		self._url = url.rstrip("/")
		self._timeout = timeout

	def __repr__(self):
		return "Client(<token hidden>)"

	def request(self, method, path, params=None, body=None):
		"""One call; returns the decoded answer (a dict), raises `PromError` otherwise."""
		url = self._url + path + (f"?{urlencode(params)}" if params else "")
		headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
		data = None
		if body is not None:
			headers["Content-Type"] = "application/json"
			data = json.dumps(body, ensure_ascii=False).encode()
		status, answer = self._transport(method, url, headers, data, self._timeout)
		if status in (401, 403):
			raise PromError(AUTH_MESSAGE, status, path)
		text = answer.get("error") if isinstance(answer, dict) else None
		if status >= 500 or (answer is None and status >= 400):
			raise PromError(RETRY_MESSAGE, status, path, retry=True)
		if status >= 400 or text:
			raise PromError(str(text or f"Prom refused the request (HTTP {status})."), status, path)
		if not isinstance(answer, dict):
			raise PromError(RETRY_MESSAGE, status, path, retry=True)
		return answer

	def get(self, path, **params):
		return self.request("GET", path, params={k: v for k, v in params.items() if v is not None})

	def post(self, path, body):
		return self.request("POST", path, body=body)

	def pages(self, path, key, limit=PAGE, **params):
		"""Every row of a list call, newest first (Prom's default order; `sort_dir` is never sent).

		`last_id` is inclusive ("identifiers no higher than"), so the next page asks for the smallest id of the page
		minus one. Only an empty page ends the list: a short one may be Prom's own cap on the page size. A page that
		does not move down ends it too (the server ignored paging).
		"""
		last_id = None
		while True:
			rows = self.get(path, limit=limit, last_id=last_id, **params).get(key) or []
			if not rows:
				return
			smallest = min(int(row["id"]) for row in rows)
			if last_id is not None and smallest > last_id:
				return
			yield from rows
			last_id = smallest - 1

	# The calls the app uses.

	def order_statuses(self):
		return self.get("/order_status_options/list").get("order_status_options") or []

	def orders(self, **params):
		return self.pages("/orders/list", "orders", **params)

	def set_order_status(self, ids, status):
		return self.post("/orders/set_status", {"status": status, "ids": [int(i) for i in ids]})

	def edit_products(self, items):
		return self.post("/products/edit", list(items))

	def groups(self):
		return self.pages("/groups/list", "groups")

	def products(self):
		return self.pages("/products/list", "products")
