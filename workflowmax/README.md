# WorkflowMAX

API v2 integration for client synchronisation, job management, job notes and time tracking, with read access to quotes, invoices, purchase orders and suppliers. Uses released Autohive SDK 2.1.0 and WorkflowMAX JSON endpoints only.

## Scope

The integration provides 23 actions for client synchronisation, job management, job notes, time tracking and reporting. Quotes and invoices are read-only. Deletion, approval, payment, document upload and webhook actions are outside this release.

The job-status lookup is omitted because the published contract lists an unversioned `job-status` path. Confirm its API v2 route before adding it. Job creation accepts a status UUID from WorkflowMAX settings or an existing job.

## Authentication

Connect through Autohive's existing **`WorkflowMax`** platform OAuth provider. Sign in to the intended WorkflowMAX organisation and approve access. The authorising user needs `Authorize 3rd Party Full Access` permission. The SDK sends the connected account's access token automatically.

The application owner must register Autohive's exact HTTPS callback and configure the matching Client ID and Secret securely in the environment's provider. App credentials are not integration action inputs and must not be included in the ZIP or source. An uploaded integration references the provider; it does not create or change its configuration.

| OAuth field | WorkflowMAX API v2 contract |
|---|---|
| Authorisation endpoint | `https://oauth.workflowmax.com/oauth/authorize` |
| Token and refresh endpoint | `https://oauth.workflowmax.com/oauth/token` |
| Grant | Authorization Code |
| Client authentication | Client ID and Secret in the form-encoded request body |
| Scopes | `openid profile email workflowmax offline_access` |
| Consent | `prompt=consent` with a validated random `state` |
| Access token lifetime | 30 minutes |
| Refresh token lifetime | 60 days; persist replacement tokens |

The scopes follow WorkflowMAX's documented authorisation request. `workflowmax` permits API use; the identity scopes support sign-in, and `offline_access` enables refresh. The connected organisation must have API access, such as a Pro or Advanced plan or an API-enabled trial. An Essentials organisation can complete OAuth successfully but API calls are rejected with HTTP 403.

Each action automatically reads the organisation UUID from the connected OAuth token and sends the API v2 **`account-id` header**. The [API v2 GET Me contract](https://api-docs.workflowmax.com/settings/me/get-v2-me) explicitly declares this header. The general authentication help article uses `account_id`; this integration follows the versioned endpoint contract. Get Me was verified in beta against an Advanced trial using this header and an automatically derived organisation UUID. WorkflowMAX documents that the organisation UUID is included in the issued JWT. Inspect tokens only with trusted local or platform tooling. `get_me` confirms the user and organisation after connecting.

If Connect reports a missing Client ID or redirects to Xero, the existing platform provider needs configuration for the current WorkflowMAX service. This cannot be repaired by uploading an integration ZIP. A successful sign-in does not guarantee API access: verify the connected organisation and its subscription. Workspace-specific connections can override a plan-level trial connection; use the intended account when testing. Refresh and the remaining API actions still need end-to-end verification.

## Actions

List actions return **one page** and never silently fetch the whole organisation. Inputs use snake_case; the implementation preserves each endpoint's documented parameter spelling. Most use `pageSize`; invoices use `pagesize`. Set `page` to the returned `next_page` to continue. Page size defaults to 100, maximum 1000. If no total is supplied, a full final page may require one extra empty request.

All actions accept an optional `account_id` override for backward compatibility. When omitted, a single organisation UUID is derived locally from the stored OAuth access token. Multiple organisations require an explicit selection; missing or malformed claims return a reconnect/override error before making any API request. Tokens are never sent to a separate decoding service, logged or returned. Explicit IDs remain supported, including for older connections. List results include the named record array, `total` (nullable), `page`, `page_size` and `next_page` (nullable). Get/create/update results return the named record object; provider record fields and requested related resources are preserved. `get_me` returns `profile`.

| Action | Endpoint |
|---|---|
| `get_me` | GET `/v2/me` |
| `list_staff` | GET `/v2/staff` |
| `list_tasks` | GET `/v2/tasks` |
| `list_job_categories` | GET `/v2/job-categories` |
| `list_clients` | GET `/v2/clients` |
| `get_client` | GET `/v2/clients/{id}` |
| `create_client` | POST `/v2/clients` |
| `update_client` | PUT `/v2/clients/{id}` |
| `list_jobs` | GET `/v2/jobs` |
| `get_job` | GET `/v2/jobs/{id}` |
| `create_job` | POST `/v2/jobs` |
| `update_job` | PUT `/v2/jobs/{id}` |
| `list_job_notes` | GET `/v2/jobs/notes` |
| `add_job_note` | POST `/v2/jobs/{id}/notes` |
| `list_timesheets` | GET `/v2/timesheets` |
| `get_timesheet` | GET `/v2/timesheets/{id}` |
| `create_timesheet` | POST `/v2/timesheets` |
| `list_quotes` | GET `/v2/quotes` |
| `get_quote` | GET `/v2/quotes/{id}` |
| `list_invoices` | GET `/v2/invoices` |
| `get_invoice` | GET `/v2/invoices/{id}` |
| `list_purchase_orders` | GET `/v2/purchase-orders` |
| `list_suppliers` | GET `/v2/suppliers` |

### Action inputs

Fields below are additional to optional `account_id`, which overrides automatic OAuth organisation selection and is needed only when that selection is unavailable or ambiguous. An asterisk marks required fields. See `config.json` for descriptions and nested schemas.

| Action | Inputs |
|---|---|
| `get_me` | None |
| `list_staff` | `updated_since`, `status`, `includes`, `page`, `page_size`, `sort`, `order` |
| `list_tasks` | `name`, `updated_since`, `status`, `includes`, `page`, `page_size`, `sort`, `order` |
| `list_job_categories` | `status`, `updated_since`, `page`, `page_size`, `order`, `sort` |
| `list_clients` | `name`, `page`, `page_size`, `updated_since`, `status`, `includes`, `sort`, `order` |
| `get_client` | `client_id`*, `includes` |
| `create_client` | `name`*, `first_name`, `last_name`, `email`, `phone`, `website`, `referral_source`, `client_manager_id`, `job_manager_id`, `favorite`, `export_code`, `custom_fields` |
| `update_client` | `client_id`*, `name`, `first_name`, `last_name`, `email`, `phone`, `website`, `referral_source`, `client_manager_id`, `job_manager_id`, `favorite`, `export_code`, `custom_fields` |
| `list_jobs` | `client_id`, `staff_id`, `updated_since`, `deleted_since`, `created_from`, `created_to`, `status`, `includes`, `page`, `page_size`, `sort`, `order` |
| `get_job` | `job_id`*, `includes` |
| `create_job` | `client_id`*, `contact_id`, `job_number`, `job_name`*, `client_order_number`, `budget`, `description`, `status_id`*, `job_category_id`, `exclude_from_estimated_billings`, `start_date`*, `due_date`*, `priority`*, `client_manager_id`, `job_manager_id`, `staff_assigned`, `custom_fields` |
| `update_job` | `job_id`*, `client_id`, `contact_id`, `job_number`, `job_name`, `client_order_number`, `budget`, `description`, `status_id`, `job_category_id`, `exclude_from_estimated_billings`, `start_date`, `due_date`, `priority`, `client_manager_id`, `job_manager_id`, `custom_fields` |
| `list_job_notes` | `updated_since`, `client_id`, `job_id`, `job_task`, `page`, `page_size`, `order`, `sort` |
| `add_job_note` | `job_id`*, `job_task_id`, `phase_id`, `title`*, `note`*, `created_by_id` |
| `list_timesheets` | `job_id`, `job_task_id`, `staff_id`, `updated_since`, `includes`, `created_from`, `created_to`, `date_from`, `date_to`, `page`, `page_size`, `sort`, `order`, `invoice_id` |
| `get_timesheet` | `timesheet_id`*, `includes` |
| `create_timesheet` | `job_task_id`*, `staff_id`*, `date`*, `minutes`, `start_time`, `end_time`, `note`, `billable`, `custom_fields` |
| `list_quotes` | `client_id`, `updated_since`, `deleted_since`, `created_from`, `created_to`, `status`, `includes`, `page`, `page_size`, `sort`, `order` |
| `get_quote` | `quote_id`*, `includes` |
| `list_invoices` | `client_id`, `updated_since`, `status`, `includes`, `created_from`, `created_to`, `page`, `page_size`, `sort`, `order` |
| `get_invoice` | `invoice_id`*, `includes` |
| `list_purchase_orders` | `job_id`, `supplier`, `updated_since`, `created_from`, `created_to`, `status`, `stock_receipt_status`, `billing_status`, `includes`, `page`, `page_size`, `sort`, `order`, `deleted_since` |
| `list_suppliers` | `name`, `updated_since`, `status`, `includes`, `page`, `page_size`, `sort`, `order` |


Create client requires a company/client name; individual-only and complex billing setup are outside this first release. Job creation requires client UUID, job name, status UUID, start and due dates, and priority. Update Job changes metadata, schedule, status, category, managers and custom fields; staff reassignment is outside this action. Updates send only supplied fields; zero and false are preserved. Explicit null clearing is not supported. The provider warns that PUT Client may replace existing data; preservation of omitted client fields must be established by the disposable-record live test before release. Do not assume preservation from a successful HTTP response alone. Client manager keys differ between create (`clientManagerUuid`) and update (`clientManagerUUID`) in the published v2 contracts.

Timesheets require the **job-task UUID**, not the catalogue task UUID. Supply either positive `minutes` or both `start_time` and `end_time`. The selected timing fields must match the organisation's timesheet entry mode: duration uses `minutes`, Start/Finish uses `start_time` and `end_time`. Dates use `YYYY-MM-DD`; times use `HH:MM`. Job identifiers may be UUIDs or job numbers. Other IDs are provider UUIDs. `includes` and status filters accept the endpoint-specific comma-separated values described in the config.

## Limits and errors

WorkflowMAX documents **60 requests per rolling minute per Client ID + Account ID pair**. HTTP 429 returns retry guidance; the integration does not retry automatically. Pace workflows and resume after the indicated delay. No automatic write replay occurs after transient network errors: the write call starts at the SDK's configured retry limit. Read requests retain the SDK's configured retry policy. Provider HTTP errors are reported with status-specific guidance without echoing response bodies, tokens or full headers.

A 401 usually needs reconnection/refresh; 403 requires checking organisation, privileges and plan; 404 requires checking the record and organisation. After a timeout or connection failure during a write, check whether the record was created or changed before retrying. Record mutations are not assumed idempotent.

## Testing

From the integrations repository root:

```powershell
hiveup validate workflowmax
hiveup test workflowmax
# In a separately prepared SDK 2.1.0 test environment:
python -m pytest workflowmax/tests/test_workflowmax_unit.py -m unit
python -m pytest workflowmax/tests/test_workflowmax_integration.py -m "integration and not destructive"
```

Live tests use the actual SDK HTTP implementation and derive the organisation UUID from `WORKFLOWMAX_ACCESS_TOKEN`; no real organisation identifier is stored in `tests/teamcity.env`. The runner obtains the token from the production CI account's `WorkflowMax` connection. Local `WORKFLOWMAX_ACCOUNT_ID` remains an optional override for manual action calls, not a live-test requirement. Read tests check every list action's first page, bounds and pagination metadata, plus get-by-ID identity where records are available. Empty organisations cause the relevant get-by-ID cases to skip explicitly.

Disposable client write tests are marked `destructive` and excluded from normal CI live runs. Run them only against a dedicated disposable organisation after setting `WORKFLOWMAX_RUN_DESTRUCTIVE_TESTS=1`. They create uniquely named synthetic clients, compare populated contact/billing fields before and after a one-field update, and never alter existing clients. Client deletion is not an exposed integration action, so successful created records remain clearly named for manual cleanup; creation failures are never retried automatically. The dedicated raw API fixture seeds billing fields the integration does not expose. No invoice/payment operations are involved.

Get Me was verified in beta against the Advanced trial without an explicit account_id. The shared Essentials organisation returned an API-plan restriction. Automated tests need a usable production CI connection; a manual beta connection does not supply CI credentials. Refresh and other write lifecycles still need separate verification.

## References

- [Official API v2 contract](https://api-docs.workflowmax.com/)
- [API access and eligible accounts](https://support.workflowmax.com/hc/en-us/articles/24773498748185-About-the-WorkflowMAX-API)
- [OAuth authentication](https://api-docs.workflowmax.com/basic/authentication)
- [Rate limits](https://api-docs.workflowmax.com/basic/rate-limiting)
- [Autohive SDK 2.1.0 integration structure](https://github.com/autohive-ai/integrations-sdk/blob/release/2.1.0/docs/manual/integration_structure.md)

Endpoint contracts reviewed 4 December 2026. The icon is adapted to 512x512 from the official WorkflowMAX API documentation logo.
