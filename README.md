# foss_prom

Prom.ua Connector («Інтеграція з Prom.ua»): a Frappe/ERPNext v16 app that connects a Prom.ua store with the standard
ERPNext documents: Prom orders become Sales Orders, stock and prices go to Prom, and Prom reads the product list from a
feed. It is not made or endorsed by Prom.ua.

## What it does

- **Stores.** `Prom Store` is one Prom cabinet, bound to one Company (several stores per site are possible). It holds the
  API token of the cabinet (a Password field, read only on the server), the warehouse, the selling price list (its prices
  go to Prom; best one kept for Prom only), an optional sales tax template (Prom prices include VAT), the order statuses
  to import and the switches below. The master switch `enabled` is off by default: while off, no job runs for the store,
  the buttons that start work refuse, and the feed answers 403. "Test connection" and "Load statuses from Prom" work while
  it is off, for the setup. The store belongs to System Manager; Item Manager and Sales Manager may only pick it in a
  link.
- **Order import** (every 10 minutes, "Import orders now"). New orders of the ticked statuses (none ticked: new and paid),
  created after "Import orders created from" (set to the moment the store is made), become **draft** Sales Orders: the
  Prom order number in `po_no` and `prom_order_id`, the order date in the site's time zone as order and delivery date,
  the store's warehouse, price list and tax template, the Prom unit prices in UAH with pricing rules ignored, UTM source
  "Prom.ua" and the order source as UTM medium (Portal, Site, Cabinet, Mobile, Bigl). The buyer is the Customer with the
  same Prom client id, else a new individual Customer with a Contact (phone, e-mail); a buyer without a Prom client id
  always gets a new Customer. Each line takes the Item linked to the Prom product in the store, else the Item whose code
  is the product's external id, else its SKU; an order with a product that matches nothing is not made, is named in the
  Error Log once a day and is tried again on every run. The buyer's comment, the delivery and payment chosen and the
  address are added as a comment on the order. Delivery cost is not added. When the total of the Sales Order (without
  the charge of its Shipping Rule) is not the order amount on Prom, for example because of a promo code, a comment says so
  and "The total differs from Prom" stays ticked until the totals match; the list of Sales Orders can be filtered by it.
  The Prom fields of a Sales Order are written by the import only: a change through the API is dropped.
- **Order changes.** Every run also reads the orders changed since the last complete run (with a 10-minute overlap) and
  updates the Prom status and payment status (Unknown, Unpaid, Paid, Refunded, Paid out) of imported orders. An order
  cancelled on Prom cancels its submitted Sales Order; when that is not possible (for example a Delivery Note exists), the
  reason goes to the Error Log and to a comment on the order. A draft order only shows the Prom status.
- **"Received" on submit.** Submitting a Sales Order of Prom tells Prom the order is received, in the background after
  the commit; a failure is logged and never blocks the submit. Nothing is sent for an order already cancelled on Prom.
  Cancelling in ERPNext sends nothing to Prom.
- **Nova Poshta** (only with the Nova Poshta Delivery app `foss_nova_poshta` and a Shipping Rule chosen in the store).
  An order delivered by Nova Poshta gets that rule and the app's delivery fields: to a branch, a parcel locker or the
  door, the branch and city when the branch is in the Nova Poshta directory, the recipient's name and phone, and cash on
  delivery when the payment option is named as Nova Poshta's cash on delivery. The door address stays in the comment.
- **Products of a store.** `Prom Item` links an Item to a store: "in the feed" and the Prom product id. The Item list
  action "Add to Prom store" links the selected items; the Item's connections show its links. A template Item (with
  variants) is never linked; its variants are.
- **Stock and prices** (every 15 minutes, "Send stock now"). Every Item of the store with a Prom product id is sent to
  Prom, 100 per call: the quantity in the store warehouse (with its children) minus what open orders reserve, never
  below zero; available or not; the price of the plain selling row of the price list (no customer, no batch, the stock
  UOM or none, valid today), left out when there is none or when the price list is not in UAH (the feed carries those
  prices with their currency); with "Send wholesale prices" the quantity prices from the selling
  Pricing Rules of the price list that set a rate from a minimum quantity for anyone; with "Mark products in stock" the
  in-stock flag. Prom's refusals are written to one Error Log entry per run.
- **Feed.** "Show feed URL" gives the address Prom reads products from (import by link in the Prom cabinet); it carries
  the store name and a random key of its own (not the API token), is built on request for System Manager and never
  stored; "Renew feed key" makes a new one. The feed lists the Items of the store marked "in the feed" (not disabled, not
  templates) with name, price, wholesale prices, category (the Item Group and its parents), the public image, the
  description for Prom (else the description) when "Descriptions in the feed" is on, the stock of stock items, the
  Item's tags as keywords and the attributes of variants. The currency is the price list's: UAH, or another one with a
  stored selling Currency Exchange to UAH (without one, the feed fails and says so in the Error Log).
- **Import from Prom** (a dialog on the store, a background job). Reads every group and product of the cabinet: groups
  become Item Groups (linked by Prom id, then by name); products are linked to Items by the store link, external id,
  SKU, or the one Item with the same name when there is no SKU; missing ones are created (code = SKU or `PROM-<id>`, the
  name in Ukrainian or Russian, the group, the unit when such a UOM exists, the description for Prom); every product gets
  a `Prom Item` in the feed. Options: rename linked items and groups as on Prom; create Item Prices and wholesale Pricing
  Rules in the store's price list (the rules apply to every selling document that uses that price list, so a separate
  price list for Prom is expected; a product whose currency on Prom is not that of the price list gets no price, and the
  summary counts them); propose the Prom stock as one draft Stock Reconciliation in a chosen warehouse, which
  the staff check and submit. A summary is shown and kept as a comment on the store.

How to check it on a test site: `docs/qa-test.md`.

## Not confirmed yet

These are not settled by Prom's public documentation and are checked with a test company in QA (`docs/qa-test.md`):
the format of the unit price text in orders, the page size and rate limits of the API, whether Prom accepts the feed's
tag set as written, whether an item code with spaces, Cyrillic letters or more than 20 characters is accepted as an offer
id, whether a price sent for a product in another currency is read in that currency, whether an Item Group name is accepted as a category id, and whether Prom returns the feed's offer id as the
product's external id.

## Security decisions

- The API token is a Password field, read with `get_password` on the server only; it is sent in the request header and
  never logged, put in a URL, an error text, a fixture or CI. Prom's requests and answers are not logged (they hold the
  buyers' personal data): an Error Log entry holds the store, the call, the HTTP status, Prom's or ERPNext's text and the
  order id.
- The feed is the only guest method. It reads, never writes; it is rate-limited; the key is compared in constant time;
  an unknown store, a disabled store and a wrong key get the same bare 403; a failure gets a bare 500 and nothing of the
  request goes into the Error Log. The key opens only the product list of that store and can be renewed.
- Every Desk method of a store is for System Manager and checks the permission on the store.

## Development

Frappe and ERPNext v16. Unit tests need no bench: `pip install ruff==0.17.3 pytest==9.2.0 pytest-cov==7.1.0 tomli
requests`, then `ruff check . && ruff format --check . && pytest --cov`. `tests/integration` runs in CI on a real bench
(Frappe and ERPNext 16, MariaDB, Redis), with and without the Nova Poshta Delivery app, against a fake Prom transport; on
your own throwaway site: `PROM_SITE=<site> PROM_SITES_PATH=<bench>/sites python -m pytest apps/foss_prom/tests/integration`
from the `sites` folder. The answers in `tests/fixtures/prom` are written from the shapes of Prom's public API
documentation with fictional data. Rules for contributors: `AGENTS.md`.

## Licence

Copyright (c) 2026 Andrii Tkachenko. Licensed under the GNU AGPL-3.0-or-later. See `LICENSE`.
No code is copied from other projects; the app does not reuse any code of the earlier Odoo modules of FOSS-On-Line for
Prom.ua, only the knowledge of the public Prom.ua API.
