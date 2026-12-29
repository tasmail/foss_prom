# Testing the app on a QA site

For a person with administrator access to a **test site** (never production) with ERPNext and the app installed, and a
**test company on Prom.ua** (registered separately, so that test orders and stock never reach a real store). The steps
marked **token** need the API token of that test company: the owner creates it in the Prom cabinet and types it into the
store form himself; it is never written into a chat, a file or a command line. Answers of Prom that settle the open
questions (README, "Not confirmed yet") are written down by hand, without names, phones or the token.

## 1. Store and connection

1. In the Prom cabinet of the test company: Settings, API tokens, create a token named `ERPNext` with read and write
   access to orders and products; copy it.
2. Open **Prom Store**, new: a name, the company, the token, a warehouse, a selling price list in UAH; save. The token
   field shows only dots after saving; "Import orders created from" is the moment of saving; "Enabled" is off.
3. **token**: Prom > "Test connection": a green message. Change one letter of the token, save, test again: a red message
   about the token. Put the right token back.
4. **token**: Prom > "Load statuses from Prom": the table lists the cabinet's statuses, new (`pending`) and paid ticked.
5. Prom > "Import orders now" while "Enabled" is off: refused. Switch "Enabled" on, save.
6. As a user with Sales Manager and Item Manager roles only: the store cannot be opened; the store can be picked in a
   Prom Item.

## 2. Orders

1. **token**: place a test order on the test company's Prom page (a fictional buyer, two products whose SKU equals an
   item code of the site). Within 10 minutes (or "Import orders now") a draft Sales Order appears: customer, contact with
   the phone, the Prom number in "Customer's Purchase Order" and in the Prom section, the Prom prices, UTM source
   "Prom.ua", a comment with the buyer's note, delivery and payment. Write down the unit price text of the order.
2. Run "Import orders now" again: no second order.
3. Place an order with a product whose SKU matches no item: no Sales Order, one Error Log entry "Prom <store>: order
   <number>" naming the product (no phone, no e-mail in it). Give the item that code: the next run imports it.
4. Place an order with a promo code or a discount: the draft has a comment with both totals and "The total differs from
   Prom" ticked; after the discount is entered in ERPNext and the order saved, the tick is gone.
5. Submit the first Sales Order: within a minute the order is "Прийнято" in the Prom cabinet.
6. Cancel that order in the Prom cabinet: within 10 minutes the Sales Order is cancelled and its Prom status is
   `canceled`. Repeat with an order that has a submitted Delivery Note: the Sales Order stays, a comment and an Error Log
   entry say why. Mark an order paid on Prom: the payment status follows.
7. With the Nova Poshta Delivery app: choose a Nova Poshta Shipping Rule in the store; a Prom order to a Nova Poshta
   branch with cash on delivery gets the rule, the branch, the city, the recipient, the phone and cash on delivery. Write
   down whether `recipient_warehouse_id` is the branch's reference.

## 3. Stock and prices

1. Link items to the store: Item list, select, Actions > "Add to Prom store". The Item's connections show the Prom link.
2. Run "Import from Prom" (section 5) or type the Prom product id into the Prom Item of an item that exists on Prom.
3. **token**: change the stock of that item (a Stock Entry) and its Item Price; "Send stock now" (or wait 15 minutes):
   the Prom cabinet shows the new quantity and price. With "Send wholesale prices" and a selling Pricing Rule of the price
   list with a rate and a minimum quantity: the quantity price on Prom. Reserve stock with a submitted Sales Order: the
   quantity on Prom drops by it.

## 4. Feed

1. Prom > "Show feed URL": a dialog with the address. Open it in a private browser window: an XML list of the items "in
   the feed" (no template items, no disabled items, no private images).
2. Change one letter of the key in the address: "Forbidden". Switch the store off: "Forbidden" with the right key too.
3. **token**: put the address into the Prom cabinet (import of products by link, with updates). Write down every
   validation message of Prom: the tag set, offer ids with spaces, Cyrillic letters or over 20 characters, Item Group
   names as category ids. After the import, write down whether the products' external id on Prom equals the item code.
4. "Renew feed key": the old address answers "Forbidden"; put the new one into the cabinet.
5. With a price list in EUR and no Currency Exchange EUR to UAH: the feed fails, the Error Log says to add one; with one,
   the feed shows the rate.

## 5. Import from Prom

1. **token**: Prom > "Import from Prom", Ukrainian names, with prices and the stock proposed for a warehouse: a summary
   appears and stays as a comment on the store. Item Groups as on Prom; products linked to existing items by SKU or
   external id, the others created; every product has a Prom Item with its Prom id; Item Prices and quantity Pricing
   Rules in the store's price list; one draft Stock Reconciliation with the Prom stock (not submitted).
2. Run it again with Russian names and "rename": nothing is created twice, names change.

## 6. Switching off

1. Untick "Enabled": no job runs for the store (Scheduled Job Log), the feed answers "Forbidden".
2. Uninstall the app on the test site (Apps): the DocTypes and the Prom fields go; Sales Orders, Customers and Items stay.
3. In the Prom cabinet, delete the test token.
