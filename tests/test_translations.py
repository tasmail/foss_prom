"""Every visible text of the app is translated into Ukrainian and Russian, by the app or by the standard catalogues.

The app only fills gaps: a text Frappe or ERPNext already translate is in `STANDARD` and never in our files (checked
against the real catalogues in `tests/integration/test_translations.py`)."""

import csv

import pytest

from tests.strings import PACKAGE, all_strings, table

# Translated by Frappe and ERPNext in both languages.
STANDARD = {
	"Address",
	"Comment",
	"Delivery",
	"Enabled",
	"Import",
	"Item",
	"Item Name",
	"Orders",
	"Paid",
	"Payment",
	"Price List",
	"Products",
	"Sales Taxes and Charges Template",
	"Status",
	"Title",
	"Unknown",
	"Unpaid",
	"Warehouse",
}
# Generic words of every ERPNext screen that the site's translation app covers; never repeated here.
PLATFORM = {"Company"}
BRAND = {"Prom"}


@pytest.mark.parametrize("language", ["uk", "ru"])
def test_every_text_is_translated(language):
	ours = table(language)
	missing = sorted(all_strings() - STANDARD - PLATFORM - BRAND - set(ours))
	assert missing == []


@pytest.mark.parametrize("language", ["uk", "ru"])
def test_the_files_hold_only_texts_of_the_app_and_no_standard_ones(language):
	ours = table(language)
	assert sorted(set(ours) - all_strings()) == []
	assert sorted(set(ours) & (STANDARD | PLATFORM)) == []
	assert all(value.strip() and value != key for key, value in ours.items())


def test_both_languages_have_the_same_texts_and_placeholders():
	uk, ru = table("uk"), table("ru")
	assert set(uk) == set(ru)
	for key in uk:
		for placeholder in ("{0}", "{1}", "{2}", "{3}"):
			assert (placeholder in key) == (placeholder in uk[key]) == (placeholder in ru[key]), key


@pytest.mark.parametrize("language", ["uk", "ru"])
def test_two_columns(language):
	with open(PACKAGE / "translations" / f"{language}.csv", encoding="utf-8", newline="") as handle:
		rows = list(csv.reader(handle))
	assert rows and all(len(row) == 2 for row in rows)
