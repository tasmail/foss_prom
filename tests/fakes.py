"""A fake Prom transport: answers from `tests/fixtures/prom`, records every request, never touches the network."""

import copy
import json
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "prom"
FAKE_TOKEN = "fake-token-for-tests"


def fixture(name):
	return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def first_page(rows_key, rows):
	"""A list call answer that pages like Prom: `last_id` keeps ids no higher than it, newest first, `limit` rows."""

	def answer(params, body):
		found = sorted(rows, key=lambda row: -int(row["id"]))
		if "last_id" in params:
			found = [row for row in found if int(row["id"]) <= int(params["last_id"])]
		return 200, {rows_key: copy.deepcopy(found[: int(params.get("limit", 100))])}

	return answer


class FakeTransport:
	"""`answers` maps "GET /path" to `(status, body)`, a body (status 200), a list of those (one per call), or a
	function of `(params, body)` that returns `(status, body)`."""

	def __init__(self, answers=None):
		self.answers = dict(answers or {})
		self.requests = []

	def __call__(self, method, url, headers, body, timeout):
		parts = urlsplit(url)
		params = dict(parse_qsl(parts.query))
		path = parts.path.split("/api/v1", 1)[-1]
		decoded = json.loads(body.decode()) if body else None
		self.requests.append(
			{
				"method": method,
				"path": path,
				"params": params,
				"headers": headers,
				"body": decoded,
				"timeout": timeout,
			}
		)
		answer = self.answers[f"{method} {path}"]
		if isinstance(answer, list):
			answer = answer.pop(0)
		if callable(answer):
			return answer(params, decoded)
		if isinstance(answer, tuple):
			return answer
		return 200, copy.deepcopy(answer)

	def calls(self, name):
		method, path = name.split(" ", 1)
		return [r for r in self.requests if r["method"] == method and r["path"] == path]
