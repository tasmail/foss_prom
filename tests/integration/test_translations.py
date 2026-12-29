"""Our `uk.csv` and `ru.csv` only fill gaps: no row gives a value for a text that Frappe or ERPNext already translate
(a translation applies to the whole site), and the texts left to them are really translated there."""

from pathlib import Path

import frappe
import pytest
from babel.messages.pofile import read_po

from tests.strings import table
from tests.test_translations import STANDARD


def standard(language):
	keys = set()
	for app in ("frappe", "erpnext"):
		with open(Path(frappe.get_app_path(app, "locale", f"{language}.po")), "rb") as handle:
			keys |= {
				f"{m.id}:{m.context}" if m.context else m.id
				for m in read_po(handle)
				if m.string and not m.fuzzy
			}
	return keys


@pytest.mark.parametrize("language", ["uk", "ru"])
def test_no_row_overrides_a_standard_translation_and_the_standard_texts_exist(language):
	catalogue = standard(language)
	assert sorted(set(table(language)) & catalogue) == []
	assert sorted(STANDARD - catalogue) == []
