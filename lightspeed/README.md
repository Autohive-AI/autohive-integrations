# Lightspeed Retail X-Series

Read store, product, stock, sale, customer, supplier, and supplier-order records from
Lightspeed Retail X-Series (formerly Vend). Includes 13 read actions and 3 write actions. It does not
support Retail R-Series or Restaurant APIs.

## Actions

All paths below are relative to:

```text
https://{domain_prefix}.retail.lightspeed.app/api/2026-10
```

| Action | Inputs | Output | API request |
| --- | --- | --- | --- |
| `get_retailer` | None | `retailer` account record | `GET /retailer` |
| `list_outlets` | Page options; optional `deleted` | `outlets` | `GET /outlets` |
| `list_products` | Page options; optional exact `sku`, `includes` | `products`, `includes` | `GET /products` |
| `get_product` | Required `product_id`; optional `includes` | `product`, `includes` | `GET /products/{id}` |
| `get_product_family` | Required `product_family_id`; optional `includes` | `product_family`, `includes` | `GET /product_families/{id}` |
| `list_inventory` | Page options; optional `product_id`, `outlet_id`, `variants`, `include_deleted` | `inventory` stock records | `POST /inventory` (read-only) |
| `search_sales` | Search options and sale filters below | `sales` | `GET /search?type=sales` |
| `get_sale` | Required `sale_id` | `sale`, with line items, payments, and provider totals | `GET /sales/{id}` |
| `search_customers` | Search options; optional `customer_code`, `first_name`, `last_name`, `company_name`, `mobile`, `phone`, `email` | `customers` | `GET /search?type=customers` |
| `get_customer` | Required `customer_id` | `customer` | `GET /customers/{id}` |
| `list_suppliers` | Page options; optional `deleted` | `suppliers` | `GET /suppliers` |
| `list_stock_orders` | Page options; optional `status`, `outlet_id`, `supplier_id` | `stock_orders` (supplier consignments only) | `GET /consignments?type=SUPPLIER` |
| `get_stock_order` | Required `stock_order_id`; optional `products_page_size`, `products_after` | `stock_order`, `products`, item pagination | `GET /consignments/{id}` and `GET /consignments/{id}/products` |
| `create_customer` | Required `customer` object with `first_name` and `last_name` | Created `customer` | `POST /customers` |
| `update_customer` | Required `customer_id`, non-empty `changes` object | Updated `customer` | `GET` then `PUT /customers/{id}` |
| `create_stock_order` | Required `name`, `outlet_id`, 1-50 `products`; optional `supplier_id`, `reference` | Created OPEN `stock_order`, confirmed `products`, `products_count` | `POST /consignments` then `POST /consignments/{id}/products` |

Record IDs are UUIDs. Use the IDs from list/search results. `get_stock_order` rejects
transfers, returns, and stocktakes. Supplier-order status filters are `OPEN`, `SENT`,
`DISPATCHED`, `RECEIVED`, or `CANCELLED`.

### Page options

Version-based lists accept `page_size` (default 100, maximum 200) and `after`.
Outlets, suppliers, stock orders, and inventory also accept `before`. Bounds are
exclusive; `after` must be less than `before`. Inventory permits up to 5,000 source
records per page and always uses ascending version order.

The result includes `count`, `source_count`, `version`, and `next_after`. Pass
`next_after` as `after` to continue. Continue until `next_after` is null. A short or
non-empty final page can still have a cursor; the next empty page ends the scan.
No list action claims to return the whole store in one request.

The inventory `outlet_id` filter and stock-order `supplier_id` filter run locally on
each fetched page because those endpoints do not provide those server filters.
`source_count` and the cursor describe the unfiltered page. Continue even when
`count` is zero. An empty filtered page does not prove that there are no matches.

`get_stock_order` returns one item page with `products_count`, `products_version`,
and `products_next_after`. Pass that cursor as `products_after` to continue until
null. The action reads the order header again with each item page.

### Products and variants

The 2026-10 API separates individual products from shared product families. A product's
`family_id` identifies its family. Read the family for shared names, descriptions,
and the complete variant group.

Product lists and product reads include `families` by default. Optional `includes`
values are `families`, `brands`, `categories`, `suppliers`, `tags`, `variant_attributes`,
`customizations`. Required family dependencies are added automatically. The provider
returns related objects in `includes`. Use `get_product_family` with a product's
`family_id` and `includes: ["composite_components"]` to read composite member products.
Only the family action accepts `composite_components`.

An exact `sku` lookup ignores all other query options in Lightspeed. The action sends
only the SKU, rejects an `after` cursor, and returns no next cursor. Use `get_product`
after the lookup if related family records are needed. The live API returns one
product object for an exact SKU; this action normalizes it to the `products` array.

### Search options and sale filters

Search actions accept `page_size` (default 100, maximum 1,000), `offset` (default 0),
optional provider `order_by`, and `order_direction` (`asc` or `desc`). They return
`count`, `total_count`, `page_info`, `version`, and `next_offset`. Pass `next_offset`
as `offset` until it is null. Results are records, not ID-only search results.

`search_sales` supports:

- `date_from`, `date_to`: ISO 8601 timestamps with `Z` or an explicit timezone offset.
  The action converts these to UTC. Naive timestamps and reversed ranges are rejected.
- `time_from`, `time_to`: local time-of-day filters, such as `09:00` and `17:00`.
  `time_to` also accepts `24:00`. Supply an IANA `timezone`, such as `Pacific/Auckland`.
- `invoice_number`, `customer_name`, `customer_id`, `user_id`, `outlet_id`, `sale_total`.
- Arrays `state`, `attributes`, `register_id`, `payment_type_id`, and `product_id`.
  These are sent as repeated query parameters, not JSON strings.

Use `search_sales` with `customer_id` to read a customer's purchase history.
Provider filtering and sorting rules apply. These actions do not calculate daily
sales, margin, or tax reports. Currency, tax fields, phone numbers, and address
postcodes remain as supplied by Lightspeed. No NZ currency or tax rate is hard-coded.

## Authentication

Use Autohive platform OAuth with provider `Lightspeed`. The provider must be installed
in the platform before users can connect a store. The required scopes are:

- `retailer:read`: read account configuration.
- `payment_types:read`: also required by the retailer endpoint.
- `outlets:read`: store outlets.
- `products:read`: products and families.
- `inventory:read`: stock records.
- `sales:read`: sale search and retrieval.
- `customers:read`: customer search and retrieval.
- `suppliers:read`: supplier lists.
- `consignments:read`: supplier stock orders and their items.
- `customers:write`: create and update customers.
- `consignments:write:stock_order`: create OPEN supplier orders and add their items.

No sales-write, stock-transfer, inventory-count, or protected product-cost scopes are requested. Existing connections
must complete OAuth consent again after adding these scopes. The platform provider's
scope list must match `config.json`.

Autohive stores the app credentials in SSM and manages OAuth tokens. The Python action
does not need the client ID or client secret. It uses the access token supplied by the
platform and the validated `domain_prefix` from `context.metadata`.

Register the exact environment callback URL in the Lightspeed developer app. The platform
callback route is `/integrations/oauth2/callback`. The authorization response supplies
the store prefix. Token exchange and refresh use that store's `/api/1.0/token` endpoint.
Refresh tokens rotate: the OAuth owner must save the replacement after each refresh.

## Write behaviour

All actions use a shared aiohttp transport with SDK result and error types. It
excludes provider response bodies, request bodies, query values, and headers from
error diagnostics. It sends each request once, disables redirects, and prevents
aiohttp from retrying PUT after a disconnect. It does not use SDK fetch retries. A network
failure or server error can occur after a change was saved. The error tells the caller
to check the store before retrying. No endpoint idempotency guarantee is assumed.
Search for existing customers before creating another record. A stock-order `reference`
can help identify an operation but is not a unique idempotency key.

Customer objects support names, company, email, mobile, phone, note, email opt-out,
SMS opt-in, and physical address fields. The exact fields and nullable values are in
`config.json`. No marketing-consent defaults are added by the integration.
`update_customer` reads the current customer, preserves its other writable fields,
and applies only `changes`. An explicit null clears a nullable field. It does not
copy balances, IDs, timestamps, or versions into the update body. The read and write
are not atomic; concurrent changes to the same customer can be overwritten.

`create_stock_order` always creates a `SUPPLIER` order with status `OPEN`. Products
must have distinct IDs and positive quantities. Each product accepts `product_id`,
`count`, and optional non-negative unit `cost`. Decimal values are sent as strings.
The action never sends a `received` quantity or advances the order's status.

Header and item creation are separate requests. If an item request fails or returns
an invalid acknowledgement, the action returns an error with the created order ID
and the number of confirmed items. The last request may still have succeeded. Inspect
that order before adding more items; do not retry the whole creation action blindly.
The action does not delete partially created orders automatically.

## Development

Use Python 3.13+ and `autohive-integrations-sdk~=2.1.0`. From the repository root:

```text
hiveup validate lightspeed
hiveup test lightspeed
```

To run the read-only live test, set `LIGHTSPEED_ACCESS_TOKEN` and `LIGHTSPEED_DOMAIN_PREFIX`
in the repository's uncommitted `.env`. Use a current OAuth token granted the configured scopes.
Do not commit credentials. Obtain a fresh token through OAuth when the token expires.

```text
pytest lightspeed/tests/test_lightspeed_integration.py -m "integration and not destructive"
```

Write tests create, update, and delete real records. Use a dedicated demo store, set
`LIGHTSPEED_WRITE_TEST_DOMAIN_PREFIX` to that store's exact prefix, and deliberately run:

```text
pytest lightspeed/tests/test_lightspeed_integration.py -m "integration and destructive"
```

These tests create uniquely named test customers and an OPEN order, verify them through
read actions, and delete their test records in cleanup. A mismatch between the declared
write-test prefix and the connected store fails before writes. Bare `-m integration`
also selects destructive tests; do not use it as the default command.

Unit tests use mocks and exercise the aiohttp transport with synthetic responses and
disconnects. The live test uses the same transport as the actions and checks the
connected retailer and the read actions. Single-record live tests skip when the store
has no record to retrieve. The default read-only tests do not create data to fill an empty store.
Client credentials alone do not authorize access to a store; an
administrator must complete the OAuth consent step first.

## Errors and limits

- Missing or invalid store metadata: reconnect the account.
- HTTP 401: reconnect if the platform cannot refresh the access token.
- HTTP 403: check the action's granted scopes and reconnect with the required scopes.
- HTTP 429: wait before retrying. The action does not retry rate-limit responses.
- Other HTTP failures: the action returns the status without the provider's response body.

API quotas depend on the account. See the current provider documentation for limits.

## Official documentation

- [Retailer endpoint and response schema](https://x-series-api.lightspeedhq.com/reference/getretailer)
- [Product API and family model](https://x-series-api.lightspeedhq.com/docs/2026_10_products_migration_guide)
- [Inventory read endpoint](https://x-series-api.lightspeedhq.com/reference/listinventoryrecords)
- [Sale and customer search](https://x-series-api.lightspeedhq.com/reference/search-1)
- [Stock orders (supplier consignments)](https://x-series-api.lightspeedhq.com/reference/getconsignments)
- [Create customer](https://x-series-api.lightspeedhq.com/reference/createcustomer)
- [Update customer](https://x-series-api.lightspeedhq.com/reference/updatecustomerbyid)
- [Create supplier order](https://x-series-api.lightspeedhq.com/reference/createconsignment)
- [Version-based pagination](https://x-series-api.lightspeedhq.com/docs/pagination)
- [OAuth authorization and refresh](https://x-series-api.lightspeedhq.com/docs/authorization)
- [OAuth scopes](https://x-series-api.lightspeedhq.com/docs/scopes)
- [Rate limits](https://x-series-api.lightspeedhq.com/docs/rate_limiting)
