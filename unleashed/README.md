# Unleashed

Autohive integration for Unleashed products, stock, prices, customers and sales orders, shipments, invoices and quotes. Includes 39 actions and connected-company identification. Uses custom API credentials for trial or paid accounts.

## Connect to Unleashed

1. Sign in to the intended Unleashed company as its Account Owner.
2. Open **Integration > Unleashed API Access** and obtain the **API ID** and **API Key**.
3. In Autohive's Unleashed connection form, enter these two values from the same company. Each company and sandbox has its own credentials.
4. When connection details are requested, the integration makes a signed, read-only `GET /Companies` call and returns the company name and GUID for Autohive's connected-account display. It does not return credentials or invent a user email.
5. Start with a read action such as `list_warehouses` or `list_products`. Use a sandbox/trial company for testing writes.

Credentials must remain private. Do not put them in source, test fixtures, screenshots, or Git. This integration uses API credentials, so no OAuth application, redirect URL, or token refresh is needed. A successful connected-company lookup does not prove that every write payload is valid; test those separately in a sandbox. Autohive treats connected-account information as best-effort metadata.

Base URL: `https://api.unleashedsoftware.com`.

Each request sends `api-auth-id`, `api-auth-signature`, `client-type: autohive/unleashed`, `Accept: application/json`, and `Content-Type: application/json`. The signature is Base64(HMAC-SHA256(percent-decoded query string, API Key)), including the empty string when there are no query parameters. The URL is encoded for transmission, but its query is percent-decoded exactly once before signing; literal plus signs are preserved. This single signing method was verified with live API requests for space-containing values, literal plus signs, ampersands, percent signs and UTF-8 text. No alternate-signature retries or local filter substitutions are used.

## Actions

List actions return `items`, `pagination` (provider metadata, or `{}` when absent), and `has_more`. They return one page at a time. When page-count metadata is absent or incomplete, a full requested page reports `has_more=true`; a partial or empty page reports false. Known unpaginated resources do not use this fallback. Paginated actions accept `page` (default 1) and `page_size` (default 200, maximum 1000). `list_currencies`, `list_sales_order_statuses` and `list_sell_price_tiers` are not paginated. No action automatically downloads the entire account.

| Action | Inputs in addition to pagination | Output |
|---|---|---|
| `get_company` | No inputs | `company`, including authoritative `BaseCurrencyCode` and `DefaultTaxRate` when returned |
| `list_products` | Optional `search`, `product_code`, `product_description`, `barcode`, `product_group`, `product_brand`, `customer_code`, `include_obsolete`, `include_attributes`, `modified_since`, `order_by` | Product items |
| `get_product` | Required `product_guid`; optional `customer_guid` | `product`; optional provider-derived `pricing_context` |
| `list_stock_on_hand` | Optional `product_guids` (comma-separated), `warehouse_code`, `warehouse_name`, `as_at_date`, `modified_since`, `is_assembled`, `order_by` | Stock items |
| `get_product_stock` | Required `product_guid`; optional `as_at_date`, `is_assembled` | `stock`, the provider response across all warehouses |
| `list_product_prices` | Optional `product_code`, `customer_code`, `as_at_date`, `modified_since`, `product_group_prices` (parent group name) | Price items |
| `list_customers` | Optional `search`, `customer_code`, `customer_name`, `contact_email`, `currency`, `customer_type`, `include_obsolete`, `include_all_contacts`, `modified_since`, `order_by` | Customer items |
| `get_customer` | Required `customer_guid` | `customer` |
| `create_customer` | Required `customer` object with `CustomerCode` and `CustomerName`; optional contact, address, tax, currency, payment and account fields | `customer` |
| `update_customer` | Required `customer_guid` and nonempty `customer` changes object | `customer` |
| `list_sales_orders` | Optional `order_number`, `customer_code`, `order_status`, `custom_order_status`, `warehouse_code`, `start_date`, `end_date`, `modified_since` | Order items |
| `get_sales_order` | Required `order_guid` | `order` including lines |
| `create_sales_order` | Required `order` object with customer, currency, warehouse, tax, exchange rate, intended RequiredDate and lines (totals can be calculated) | `order` |
| `update_sales_order` | Required `order_guid` and nonempty `order` header changes; optional open OrderStatus | `order`, `verification` |
| `list_warehouses` | Optional `warehouse_code`, `warehouse_name`, `include_obsolete`, `modified_since` | Warehouse items |
| `list_currencies` | Optional `in_use`; no pagination | Currency items; `in_use=true` excludes the base currency |
| `list_taxes` | Optional `can_apply_to_revenue`, `can_apply_to_expenses` | Tax items |
| `list_payment_terms` | None other than pagination | Payment term items |
| `list_sales_order_statuses` | Optional `include_obsolete`, `modified_since`; no pagination | Fixed and custom statuses |
| `list_customer_delivery_addresses` | Optional customer-code prefix and modified-since filter; pagination | Customer delivery-address items |
| `list_customer_types` | Pagination | Customer type items |
| `list_sell_price_tiers` | None; not paginated | Configured sell-price tier items |
| `list_delivery_methods` | Optional name prefix and modified-since; pagination | Delivery method items |
| `list_shipping_companies` | Optional include_obsolete; pagination | Shipping company items |
| `list_salespersons` | Pagination | Salesperson items |
| `list_sales_order_groups` | Pagination | Sales order group items |
| `list_sales_invoices` | Optional invoice/order number, customer code, status, dates, payment_received, serial_batch; pagination | Existing invoice items; read-only |
| `get_sales_invoice` | Required invoice_guid | `invoice`; read-only |
| `list_sales_quotes` | Optional quote number, customer code, status, dates, source_id; pagination | Existing quote items; read-only |
| `get_sales_quote` | Required quote_guid | `quote`; read-only |
| `add_sales_order_line` | Required order_guid and line (Product, OrderQuantity, UnitPrice); optional serial_batch and tracking | Saved parent `order`, `verification` |
| `update_sales_order_line` | Required order_guid, line_guid and line changes; quantity, price, discount or comments | Saved parent `order`, `verification` |
| `remove_sales_order_line` | Required order_guid and line_guid | Saved parent `order`, `verification` |
| `complete_sales_order` | Required order_guid | Saved parent `order`, `verification` |
| `list_sales_shipments` | Optional order number, status, warehouse, dates, serial_batch and ordering; pagination | Shipment items |
| `get_sales_shipment` | Required shipment_guid | `shipment`, including available batch/serial details |
| `create_sales_shipment` | Required shipment with OrderNumber, open ShipmentStatus and SalesShipmentLines; optional serial_batch | `shipment`, `verification` |
| `update_sales_shipment` | Required shipment_guid and nonempty shipment changes; optional serial_batch | `shipment`, `verification` |
| `dispatch_sales_shipment` | Required shipment_guid and dispatch_date; optional tracking_number and shipping_company | `shipment`, `verification` |

All eleven write actions also return `verification`, which separates API acceptance from the independent read-back result. A successful tool call with verification status `mismatch` or `unverified` is not confirmation that the requested business outcome was saved correctly.

GUID comparisons ignore letter case, including nested references and line identities; other business strings remain case-sensitive. Provider records are returned without rewriting their GUIDs. `DeliveryContact.UseDefaultDeliveryAddress` is a write-only instruction and is not expected in GET responses. When it is true and the saved contact matches, address fields may legitimately change (explicit address fields are ignored by Unleashed, except `DeliveryInstruction`). Verification resolves the contact and its named customer address through read-only resources and checks the saved address. Missing or partial source evidence is reported as `unverified` with the saved order for review. Incorrect contacts, unsaved delivery instructions and unrelated changes still report `mismatch`. A false instruction does not relax address preservation checks. Do not repeat an accepted write to resolve an unverified result.

The complete input and output schemas are in `config.json`. Action inputs use snake_case; fields inside `customer` and `order` follow Unleashed's PascalCase names. Provider record fields, decimal values and dates are preserved in outputs; dates can include Unleashed's `/Date(milliseconds)/` format. Query dates use UTC ISO dates/timestamps; historical and start/end dates use `YYYY-MM-DD`.

Code/name/email prefix filters are not exact-match lookups. Customer `search` is case-sensitive. When selecting a record from a filtered list, verify its returned code and GUID. `order_number` overrides other sales-order filters; a custom status filter overrides the fixed status filter. Stock-on-hand can omit products with no transaction history, so missing stock results do not establish zero availability. Customer lists with `include_all_contacts=true` include at most 100 contacts per customer.

### Create a customer

```json
{
  "customer": {
    "CustomerCode": "ACME",
    "CustomerName": "Acme Ltd",
    "ContactFirstName": "Jane",
    "ContactLastName": "Smith",
    "Email": "orders@example.com",
    "Currency": {"CurrencyCode": "NZD"}
  }
}
```

References accept an existing GUID or the documented code. `PaymentTerm` is the description returned by `list_payment_terms`. Customer creation/update handles the primary contact; separate contact management is outside this release.

### Create a sales order

```json
{
  "order": {
    "Customer": {"CustomerCode": "ACME"},
    "Currency": {"CurrencyCode": "NZD"},
    "Warehouse": {"WarehouseCode": "MAIN"},
    "ExchangeRate": 1,
    "RequiredDate": "2030-01-15",
    "Tax": {"TaxRate": 0.15},
    "TaxRate": 0.15,
    "SubTotal": 20,
    "TaxTotal": 3,
    "Total": 23,
    "SalesOrderLines": [
      {
        "LineNumber": 1,
        "Product": {"ProductCode": "WIDGET"},
        "OrderQuantity": 2,
        "UnitPrice": 10,
        "LineTotal": 20,
        "TaxRate": 0.15,
        "LineTax": 3
      }
    ]
  }
}
```

Use real reference codes from the connected company. Customer and currency must agree. The create-order schema supports tax-exclusive product lines in base units; charge lines, tax-inclusive entry, initial batch/serial allocation and alternate units are outside that schema. Explicit tracking is supported by the new add-line and shipment actions.

Orders are always created as **Parked**; `Completed` is rejected. Unleashed generates an order number when omitted. A GUID is generated locally when omitted for either customer or order creation; callers can provide a GUID to reconcile an uncertain response.

Unleashed requires totals in its API payload. The action calculates omitted line numbers, line totals, line taxes and order totals from the explicit quantities, prices, discounts and tax rates. Explicit amounts are never silently replaced; the integration checks unique line numbers, discounted unit prices rounded half-up to four decimals, extended line totals and tax rounded half-up to two decimals, and matching order totals with decimal arithmetic before sending a create request. The provider remains responsible for business validation, currency rules and minimum selling prices.

### Updates and preservation

Updates fetch the current record and preserve nonempty writable fields while applying supplied changes. Customer POST and sales-order PUT use separate field sets. Null optional values, read-only audit fields and rich GET-only reference metadata are not copied into the write request. Existing nested references are restricted to documented write fields. Explicitly supplied address arrays replace the full array; include every address that should remain. Address default flags and delivery instructions are supported.

Customer codes cannot be changed. Existing customer name, code, currency, payment term, primary-contact details and other populated writable values are retained during a Notes-only update. Identity references are replaced when explicitly changed so old GUIDs are not combined with new codes.

Order header updates support **open Parked, Placed and Backordered orders**: open status, comments, customer reference, delivery fields/contact, required date, custom status, salesperson/group, warehouse, exchange rate and tax reference. The PUT includes required status, exchange rate, tax and warehouse, plus other populated editable headers. It carries the fetched OrderDate for preservation because beta testing showed that omitting it resets it to the current date, despite the documentation marking it N/A for PUT. Callers cannot edit OrderDate through this action. It excludes customer, currency, GUID, order number, financial totals and line records. Lines are not resubmitted or edited; the provider's header operation preserves them. GET-format .NET OrderDate and RequiredDate values are converted to ISO timestamps for PUT. An absent OrderDate stops a header write rather than inventing a date. When an existing RequiredDate is null/absent, the action stops before any write unless the caller supplies the intended date. Null clearing is not advertised because the provider's write contract does not guarantee it. New orders also require an explicit intended RequiredDate, so newly created records can be updated predictably. No synthetic dates, customer names or prices are inserted. An explicitly null delivery-contact GUID can clear the contact. Dedicated actions now cover order line edits, order completion and shipments. Purchase orders, whole-order deletion and shipment deletion remain outside this release.

Read/merge/write is not an atomic transaction; an intervening edit in Unleashed can be overwritten. Avoid simultaneous edits to the same record.

## Errors and API usage

- HTTP 400: check required fields, reference codes, currency/tax rules, totals and editable status.
- HTTP 401/403: check the API ID and Key belong to the same company and remain valid.
- HTTP 404: check the record GUID and connected company.
- HTTP 429: respect the returned retry interval when supplied and check the account's API allowance. Allowances depend on the subscription; this integration does not assume a fixed quota.
- Network failures: reads use the SDK retry behaviour. Automatic write retries are suppressed because a timeout can occur after a record was saved. Check the returned/reported GUID or business code before manually retrying. This is reconciliation guidance, not a guarantee that repeated create calls are idempotent.

HTTP errors return `ActionError` with status and actionable guidance. Known provider validation-message fields are included for HTTP 400/409/422/500 when available, with credentials and signatures redacted. Arbitrary response objects and HTML are not returned. HTTP 403 guidance covers signing/encoding as well as credentials. HTTP 503 guidance distinguishes read retries from uncertain writes. Input/output schema validation is handled by the SDK.

## Development and validation

### Update behaviour and lifecycle verification

The integration checks the effective order-date pair before header writes. RequiredDate cannot precede OrderDate. A conflicting existing record needs an explicit valid RequiredDate; the integration does not invent replacement dates or silently repair records. See the provider's [Sales Order date rules](https://help-unleashed.theaccessgroup.com/en/articles/11582055-sales-orders).

Dedicated line actions use POST/PUT/DELETE line endpoints. The provider assigns new line identities; verification requires exactly one new line with the requested business values while preserving existing lines. Product replacement requires remove/add because the line PUT contract does not permit changing Product. Charge-line editing is outside this release.

Open order statuses can be updated where the provider permits. Completion and dispatch are separate explicit operations with stock, invoicing and accounting consequences. Creating a Parked order does not guarantee that stock is unallocated.

Shipment updates preserve fetched writable fields, tracking and retained line GUIDs. Explicit line-array replacements must include every retained line. Dispatched shipments permit only Comments, TrackingNumber and ShippingCompany changes. A companion status-enum change is expected only when the explicitly requested status is independently confirmed; unrelated changes still produce a mismatch.

All accepted writes are independently retrieved. Completion checks status, customer, currency, dates and ordered commercial values; provider-generated accounting and fulfilment effects are not fully audited. Dispatch checks saved status/date, writable lines and retained headers. Generated costs may change. Verification is not a stock-ledger or external accounting reconciliation.

All offline fixtures use synthetic identifiers, product values and dates. The opt-in live tests are read-only and obtain credentials from the environment. Do not commit credentials or provider exports.

#### Pricing for normal orders

Unleashed documents the precedence as customer pricing, then quantity pricing, then the customer's sell-price tier (and applicable customer discount), then the product DefaultSellPrice. An empty ProductPrices result is not a missing DefaultSellPrice. Product price fields do not necessarily contain a currency field; use the actual customer/transaction currency and configured pricing policy, rather than assigning company base currency to every catalogue value or performing an invented conversion. Sell price tiers are not currency-specific in Unleashed and populate as configured regardless of the customer's currency; a tier name is not a currency identifier. Retrieve Get Company for authoritative account base currency and use the configured exchange rate when trading in another currency.

Sources: [Customer Pricing hierarchy](https://intercom.help/unleashed-support/en/articles/11582144-what-is-the-customer-pricing-hierarchy), [Sell Price Tiers](https://intercom.help/unleashed-support/en/articles/11582525-sell-price-tiers), [Product Sale tab](https://intercom.help/unleashed-support/en/articles/11581958-products).

Customer updates verify primary-contact companion changes against the retained Contacts array and type/tax pairs against provider reference data. Unrelated contacts and fields remain checked. Missing reference evidence is reported as `unverified`, without replaying an accepted write.

#### Verified scope

The same implementation serves trial, sandbox and paid accounts. No test customer identifiers, test prices or trial-only branches exist in runtime code. Offline tests exercise arithmetic, verification, preservation, errors and date guards. Live read-only verification covered all read actions, pricing context, both formerly failing space filters and additional special-character searches. Live write verification remains a beta test: no account writes were made while building this release. Read/merge/write is not atomic and cannot prevent a concurrent provider-side edit; unexpected read-back differences are reported, not automatically repaired.

Python 3.13+ is required. From the repository root:

```powershell
python -m pip install -r unleashed/requirements.txt
hiveup validate unleashed
hiveup test unleashed
```

Offline tests cover every configured action, schema/auth failures, request signing against an actual localhost HTTP receiver, pagination, preservation during updates, order totals, uncertain-write retry suppression and connected-company display. Live provider tests are opt-in and read-only:

```powershell
# Set UNLEASHED_API_ID and UNLEASHED_API_KEY privately in your environment.
python -m pytest unleashed/tests/test_unleashed_integration.py -m integration
```

No real account writes are performed by the test suite. Before deployment, manually validate customer/order writes, date preservation, line edits, completion, partial shipment creation, shipment updates and dispatch in a sandbox with known products, customers, currency, warehouse and tax settings. Passing mocks does not replace this check.

## References and assets

- [Unleashed API documentation](https://apidocs.unleashedsoftware.com/)
- [Authentication](https://apidocs.unleashedsoftware.com/AuthenticationHelp)
- [Customers](https://apidocs.unleashedsoftware.com/Customers)
- [Sales orders](https://apidocs.unleashedsoftware.com/SalesOrders)
- [Pagination](https://apidocs.unleashedsoftware.com/Pagination)
- [Connected-account SDK conventions](https://github.com/autohive-ai/integrations-sdk/blob/release/2.1.0/docs/manual/connected_account.md)

`icon.png` is the current official Unleashed red cube favicon, fitted on a 512Ãƒâ€”512 white canvas. Source: `https://www.unleashedsoftware.com/media/42vklhrx/unleashed-software-favicon-cube-180x180.png`. It is a provider brand asset, not an original Autohive logo.

## v2.1.4 regression changes

- Line PUT sends a freshly calculated `DiscountedUnitPrice` alongside retained/requested `UnitPrice` and `DiscountRate`. Decimal arithmetic supplies the exact companion; line extension rounds the discounted unit to four decimals before quantity and then money to two decimals. Independent verification checks saved discounts, line amounts and order totals when line tax evidence is present. Provider persistence still requires the live regression test; a mismatch never triggers a repeat write.
- Customer address `IsDefault=true` is rejected before writing. It is returned as provider default-address state, but setting it on customer creation did not establish a default delivery-address association. Use Unleashed customer contact maintenance to associate a contact's `DeliveryAddress` with an existing named Shipping address. This integration does not silently perform a second contact write or promise that adding an address assigns it to a contact. Existing address default flags are not replayed as writable properties during customer updates; read-back still checks preservation.
- Primary-contact updates obtain complete contact-resource evidence when Customer GET omits Contacts. They preserve missing primary fields from that snapshot and compare secondary contacts. Missing before evidence stops the write; missing after evidence returns accepted/unverified. Truncated contact evidence is not treated as complete.
- Paged list actions reject provider page-number mismatches, including a request beyond the final page being clamped to the last page. No duplicated final-page records are returned as a new successful page. Normal traversal stops at `has_more=false`; metadata-free full-page fallback remains supported.
- Completion preserves unrelated business fields and returns `completion_effects`: related shipment/invoice dates, date warnings, changed workflow fields and cost changes. PaymentDueDate, completion/received timestamps, allocation and generated document references are explicit workflow companions. Invoice/dispatch dates are provider defaults, not controllable inputs to this action. Raw dates are never shifted to make them match OrderDate; order verification and document evidence have separate statuses. Failed post-completion reads never cause a second completion.
- `Get Company` returns a separate `integration_version` so a test run can identify the uploaded package. The provider company record is unchanged.

### Completion dates and account settings

Unleashed documents UTC for several workflow dates and supports an account-level Sales Date Refactor setting that changes API date/time behaviour. The observed prior-day invoice/dispatch values are not proof of a conversion bug: the completion request sends no dates, and provider defaults can differ from OrderDate. `completion_effects` exposes the evidence and flags differing calendar dates for review. Its calendar interpretation uses the API UTC representation; it does not assert the company's local business date or external accounting export status. Compare the provider UI/account settings before production sign-off. No timezone setting is changed by this integration.

References: [Sales order line PUT contract](https://apidocs.unleashedsoftware.com/SalesOrders), [customer and contact fields](https://apidocs.unleashedsoftware.com/Customers), [API dates](https://apidocs.unleashedsoftware.com/DateFormat), [Sales Date Refactor account setting](https://help-unleashed.theaccessgroup.com/en/articles/11582263-access-financials-before-the-integration).

## v2.1.5 regression changes

Completion compares retained line business fields after recursively excluding provider audit fields (`CreatedBy`, `CreatedOn`, `LastModifiedBy`, `LastModifiedOn`). Refreshed audit metadata cannot make an otherwise preserved line fail verification. Line identities, quantities, prices, discounts, taxes, totals and unrelated business fields remain protected. Completion cost companions and document-date warnings remain visible. This corrects a reproducible audit-only false mismatch; a live mismatch must still be investigated rather than automatically retried.

Both HTTP-5xx write-error paths retain the request body's record GUID when present, including locally generated customer/order/shipment GUIDs. A server error does not prove a write failed. Use the returned GUID to retrieve the original record before deciding whether another write is appropriate. Automatic write retries remain disabled; missing GUIDs are not invented for operations that have none. Offline tests exercise SDK-raised and returned HTTP 500/503 responses through the public create actions, including locally generated request GUIDs, with one write only. No live server error or stock movement is induced by these tests.
