from foss_prom.prom_api import catalog
from tests.fakes import fixture


def test_available_quantity_is_stock_minus_reserved_and_never_negative():
	assert catalog.available_qty(10, 3) == 7 and catalog.available_qty(2, 5) == 0
	assert catalog.available_qty(None, None) == 0


def test_a_push_row_for_a_stock_item():
	assert catalog.push_item("800000001", 7.9, True, 1234.5, None, False) == {
		"id": 800000001,
		"presence": "available",
		"quantity_in_stock": 7,
		"price": 1234.5,
	}


def test_no_stock_means_not_available_and_no_price_means_no_price():
	row = catalog.push_item("1", 0, True, None, None, True)
	assert row == {"id": 1, "presence": "not_available", "quantity_in_stock": 0, "in_stock": False}


def test_a_service_is_available_without_a_quantity():
	assert catalog.push_item("2", 0, False, 500, None, True) == {
		"id": 2,
		"presence": "available",
		"price": 500.0,
		"in_stock": True,
	}


def test_wholesale_prices_are_sorted_and_an_empty_grid_is_sent():
	row = catalog.push_item("3", 5, True, 100, [(50, 80), (10, 90)])
	assert row["prices"] == [
		{"price": 90.0, "minimum_order_quantity": 10.0},
		{"price": 80.0, "minimum_order_quantity": 50.0},
	]
	assert catalog.push_item("3", 5, True, 100, [])["prices"] == []
	assert "prices" not in catalog.push_item("3", 5, True, 100, None)


def test_batches_of_100():
	assert [len(b) for b in catalog.batches(range(250))] == [100, 100, 50]
	assert list(catalog.batches([])) == []


def test_push_errors():
	assert catalog.push_errors(fixture("products_edit")) == ["800000002: Товар не знайдено"]
	assert catalog.push_errors({"errors": {"5": "gone"}}) == ["5: gone"]
	assert catalog.push_errors({"errors": ["bad"]}) == ["bad"]
	assert catalog.push_errors(None) == [] and catalog.push_errors({"processed_ids": [1]}) == []


def test_groups_come_parents_first_in_the_chosen_language():
	rows = catalog.group_rows(fixture("groups_list")["groups"], "ru")
	assert rows == [
		{"id": "600000001", "name": "Корневая группа", "parent": "", "is_group": 1},
		{"id": "600000002", "name": "Вымышленные товары", "parent": "600000001", "is_group": 1},
		{"id": "600000003", "name": "Вымышленные мелочи", "parent": "600000002", "is_group": 0},
	]


def test_a_group_with_an_unknown_parent_or_a_cycle_still_comes():
	rows = catalog.group_rows([{"id": 1, "name": "A", "parent_group_id": 99}], "uk")
	assert rows == [{"id": "1", "name": "A", "parent": "99", "is_group": 0}]
	cycle = [{"id": 1, "name": "A", "parent_group_id": 2}, {"id": 2, "name": "B", "parent_group_id": 1}]
	assert {(r["id"], r["parent"]) for r in catalog.group_rows(cycle, "uk")} == {("1", ""), ("2", "")}
	assert catalog.group_rows([{"id": 7, "name": ""}], "uk")[0]["name"] == "7"


def test_product_rows():
	one, two, service = (catalog.product_row(p, "uk") for p in fixture("products_list")["products"])
	assert one == {
		"prom_product_id": "800000001",
		"external_id": "",
		"sku": "PROM-TEST-1",
		"name": "Вигаданий товар один",
		"description": "<p>Опис один</p>",
		"group_id": "600000003",
		"uom": "шт",
		"is_stock_item": 1,
		"price": 1234.5,
		"currency": "UAH",
		"wholesale": [(10.0, 1100.0), (50.0, 1000.0)],
		"quantity": 7,
	}
	assert two["external_id"] == "PROM-TEST-2" and two["description"] == "" and two["quantity"] == 0
	assert service["is_stock_item"] == 0 and service["quantity"] is None
	assert catalog.product_row({"id": 9, "name": "X"}, "ru")["group_id"] == ""


def test_a_prom_id_is_plain_digits():
	assert catalog.is_prom_id("800000001")
	assert not any(catalog.is_prom_id(value) for value in ("", "80-1", "abc", "1.5", "²", " 1"))
