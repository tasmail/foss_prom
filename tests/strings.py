"""Every user-visible source string of the app: DocType names, labels, descriptions and Select options, the custom
fields, the `_()` and `__()` strings of the Python and JavaScript files and the texts shown through a variable."""

import ast
import json
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "foss_prom"


def _meta_strings(meta):
	found = set()
	for field in meta.get("fields", []):
		if field.get("hidden"):
			continue
		found |= {field.get("label", ""), field.get("description", "")}
		if field.get("fieldtype") == "Select":
			found |= set(field.get("options", "").split("\n"))
	return found


def doctype_strings():
	found = set()
	for path in sorted(PACKAGE.glob("prom/doctype/*/*.json")):
		meta = json.loads(path.read_text(encoding="utf-8"))
		found.add(meta["name"])
		found |= _meta_strings(meta)
	return found


def custom_field_strings():
	from foss_prom.setup.fields import custom_fields

	found = set()
	for fields in custom_fields().values():
		found |= _meta_strings({"fields": fields})
	return found


def python_strings():
	found = set()
	for path in sorted(PACKAGE.rglob("*.py")):
		for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
			if (
				isinstance(node, ast.Call)
				and isinstance(node.func, ast.Name)
				and node.func.id == "_"
				and node.args
				and isinstance(node.args[0], ast.Constant)
			):
				found.add(node.args[0].value)
	return found


def js_strings():
	found = set()
	pattern = re.compile(r"""__\(\s*(["'`])((?:(?!\1)[^\\]|\\.)*)\1""", re.DOTALL)
	for path in sorted(PACKAGE.rglob("*.js")):
		found |= {m.group(2) for m in pattern.finditer(path.read_text(encoding="utf-8"))}
	return found


def variable_strings():
	"""Texts translated through a variable: Prom error messages, the order note labels, the module and the app."""
	from foss_prom import hooks
	from foss_prom.prom_api import client, orders

	return {client.RETRY_MESSAGE, client.AUTH_MESSAGE, *orders.NOTE_LABELS, "Prom", hooks.app_title}


def all_strings():
	return (
		doctype_strings() | custom_field_strings() | python_strings() | js_strings() | variable_strings()
	) - {""}


def table(language):
	import csv

	with open(PACKAGE / "translations" / f"{language}.csv", encoding="utf-8", newline="") as handle:
		return {row[0]: row[1] for row in csv.reader(handle) if row}
