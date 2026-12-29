"""The stored answers are fiction: Prom's shapes from the API documentation, fake ids, fictional phones, no token."""

import re

import pytest

from tests.fakes import FIXTURES

FAKE_REF = re.compile(r"^00000000-0000-4000-8000-[0-9a-f]{12}$")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
FICTION_PHONES = {f"38000000000{n}" for n in range(10)}
FILES = sorted(FIXTURES.glob("*.json"))
EMAIL = re.compile(r"[\w.+-]+@([\w-]+\.)+[\w-]+")


def problems(text):
	found = []
	if re.search(r"(?i)bearer|token|authorization", text):
		found.append("a token")
	if re.search(r"(?<![0-9a-zA-Z_])[0-9a-zA-Z_]{32,}(?![0-9a-zA-Z_])", text):
		found.append("a long random-looking string")
	found += [ref for ref in UUID.findall(text) if not FAKE_REF.match(ref)]
	found += [p for p in re.findall(r"\+?380\d{9}", text) if p.lstrip("+") not in FICTION_PHONES]
	found += [m.group(0) for m in EMAIL.finditer(text) if not m.group(0).endswith("@example.com")]
	return found


def test_there_are_fixtures():
	assert len(FILES) >= 5


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_a_fixture_holds_no_real_phone_mail_reference_or_token(path):
	assert problems(path.read_text(encoding="utf-8")) == []


def test_the_check_catches_real_looking_data():
	bad = '{"phone": "+380501234567", "email": "buyer@shop.invalid", "x": "Bearer abc", "ref": "8d5a980d-391c-11dd-90d9-001a92567626"}'
	assert len(problems(bad)) == 4
