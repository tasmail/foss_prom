import json
from pathlib import Path

DOCTYPES = Path(__file__).resolve().parent.parent / "foss_prom" / "prom" / "doctype"
FOLDERS = sorted(p.name for p in DOCTYPES.iterdir() if p.is_dir() and not p.name.startswith("__"))


def load(folder):
	return json.loads((DOCTYPES / folder / f"{folder}.json").read_text())


def fields(folder):
	return {f["fieldname"]: f for f in load(folder)["fields"]}


def test_only_the_store_its_statuses_and_the_item_link_exist():
	assert FOLDERS == ["prom_item", "prom_store", "prom_store_status"]


def test_the_store_belongs_to_system_manager_others_may_only_pick_it():
	permissions = load("prom_store")["permissions"]
	full = [p for p in permissions if p.get("read")]
	assert [p["role"] for p in full] == ["System Manager"]
	for permission in permissions:
		if permission["role"] != "System Manager":
			assert set(permission) == {"role", "select"}


def test_the_store_is_off_by_default_and_its_secrets_are_password_fields():
	store = fields("prom_store")
	assert store["enabled"]["default"] == "0"
	assert store["api_token"]["fieldtype"] == "Password" and store["api_token"]["reqd"] == 1
	assert store["feed_key"]["fieldtype"] == "Password" and store["feed_key"]["hidden"] == 1
	assert "feed_url" not in store  # built on request, never stored
	assert [f for f in store if "token" in f or "key" in f] == ["api_token", "feed_key"]


def test_two_order_times_one_set_by_the_user_one_hidden_cursor():
	store = fields("prom_store")
	assert store["orders_from"]["fieldtype"] == "Datetime" and not store["orders_from"].get("read_only")
	assert store["orders_cursor"]["hidden"] == 1 and store["orders_cursor"]["read_only"] == 1


def test_the_item_link_has_no_sync_timestamp():
	assert set(fields("prom_item")) == {
		"prom_store",
		"item_code",
		"item_name",
		"column_break_link",
		"in_feed",
		"prom_product_id",
	}
	assert {p["role"] for p in load("prom_item")["permissions"]} == {
		"System Manager",
		"Item Manager",
		"Sales Manager",
	}


def test_the_status_table():
	doc = load("prom_store_status")
	assert doc["istable"] == 1 and set(fields("prom_store_status")) == {"status", "title", "import"}


def test_field_order_matches_the_fields():
	for folder in FOLDERS:
		doc = load(folder)
		assert doc["field_order"] == [f["fieldname"] for f in doc["fields"]]
		assert doc["module"] == "Prom"
