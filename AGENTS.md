# AGENTS.md

Rules for AI coding agents and humans working in this repository. The app is item 5 of `docs/roadmap-ukraine-gaps.md` in
`tasmail/erpnext-infra`; the rules of that repository's `AGENTS.md` apply here too.

## Scope and status

The app connects a Prom.ua store with ERPNext v16 on top of the standard documents: orders are Sales Orders with a
Customer and a Contact, stock comes from Bins, prices from Item Prices and Pricing Rules, failures go to the Error Log. The
only DocTypes of the app are the store (`Prom Store` with its status table) and the link of an Item to a store
(`Prom Item`). The scope is that of the earlier Odoo connector: no messages, no refunds, no receipts, no waybill number
sent back to Prom, no other marketplaces. Do not add a feature, a setting, a DocType or an endpoint without the owner's
word; prefer the standard ERPNext document to a new one.

## How work is done

1. **Analysis**, **grilling** of open decisions, a written **plan** and its **independent review**.
2. **Implementation** on a branch, as a pull request.
3. The pull request is reviewed on its exact head by an independent reviewer; a later commit needs a new review.
4. **Merge** only on the owner's command, only the reviewed head, after checking the PR state and CI.
5. **Deploy** (a build, installing the app on a site) only on the owner's explicit command, QA before production.

Nothing is pushed to `main`; check a PR with `gh pr view <n> --json state,headRefName` before touching it, and never reuse a
merged or closed branch.

## Rules

- **English everywhere** in the repository: code, comments, commits, PRs, docs, messages. No AI attribution, no
  `Co-Authored-By`, no session links, no model names.
- **The API token never leaves the server.** It is a Password field read with `get_password` on the server only, sent in
  the request header; it is never logged, never put in a URL, an error text, a fixture, CI or a commit. Requests and
  answers of Prom are not logged (they hold personal data of buyers).
- **The feed is the only guest method** and only reads. Its key is not the API token; a wrong key, an unknown store and
  a disabled store get the same answer; nothing of the request goes into a log.
- **No code from the Odoo modules** (`foss-extra-addons`): the app is a rewrite; only the knowledge of the public Prom API
  is reused. Code copied from any other project is named in the README with its licence.
- **Fixtures are fiction.** `tests/fixtures/prom/*.json` hold answers written from the shapes of the API documentation,
  with fake ids, names, phones and e-mails; `tests/test_fixtures.py` fails on anything that looks real.
- **Nothing client-specific**: no company's payment option ids, fields or names in the code.
- Customer texts carry no technical detail (no API names or file paths).
- **Do not claim what is not true** in the README or any text; what Prom's documentation does not settle is listed in
  the README under "Not confirmed yet".

## Code conventions

- Frappe and ERPNext v16, flit, Python `>=3.10`; `dependencies = []` in `pyproject.toml`.
- **Tabs**, line length 110 (`ruff format`).
- Commit messages: one imperative English sentence without a prefix ("Add ...", "Fix ..."), one logical change per commit.
- Logic lives in `foss_prom/prom_api/`, which never imports Frappe: the client with an injectable transport and paging,
  the order mapping, the push payloads and the feed XML. The files that import Frappe (the DocType controllers,
  `orders.py`, `stock.py`, `feed.py`, `catalog_import.py`, `items.py`, `jobs.py`, `frappe_glue.py`) stay thin, are
  omitted from the coverage gate in `pyproject.toml`, and run in the integration job of CI against a fake transport.
- The background work commits per order or product and undoes a failed one with a savepoint, never with a full rollback.
- Every visible text has a Ukrainian and a Russian row in `foss_prom/translations/`, unless Frappe or ERPNext already
  translate it: then it has none (`tests/test_translations.py`, `tests/integration/test_translations.py`).
- Unit tests run without a bench; `tests/integration` runs in the bench job of CI and is skipped without Frappe.
- Format and lint locally before a push; CI runs `ruff check`, `ruff format --check` and `pytest --cov` (gate 90 percent).
