# Core Inspection

Use these 31 read-only actions to find equipment, check job progress, review inspections and retrieve certificates. The integration only sends GET requests.

## Connect a site

1. Ask support@coreinspection.com for a dedicated API login with an email unique to this site. An active administrator login also works. Both grant **site-wide read and write access**, including user permissions. Restrict access to the connection accordingly.
2. Enter the login email and password in the Autohive connection form. The integration uses HTTP Basic over HTTPS at `https://api4.coreinspection.com`.
3. Run `list_job_statuses` with `{}` to check the credentials. Technician, contractor, read-only and customer portal logins cannot use this integration. The separate Customer API equipment feed is outside its scope.

## Working with records

Core generally uses camelCase for paged lists and PascalCase for individual records. Outputs preserve that casing. Lists return `items`, individual lookups return `record`, and downloads return a platform `files` array. The integration excludes private login links and selected internal storage fields. Lists can include inactive records, so check active flags where available.

- **Read changes** with `modified_since` in UTC. Save the poll start time for the next run and deduplicate overlapping results. Jobs require one status per call. Start and completion upper bounds are exclusive. Equipment needs a location or timestamp.
- **Page** from 1 using `next_page` until null. Jobs, inspections, service records and equipment have 200 rows per page. Reports default to 100 and allow 1–1000. Jobs and reports can require one final empty page. Unpaged lists return the entire matching set.
- **Download** one inspection PDF or a ZIP by job or inclusive date range. Core limits each ZIP to 200 certificates and up to 50 newly generated ones. A `warning` signals partial generation. Check `_errors.txt` inside the ZIP for details. Split large date ranges or retrieve individual PDFs.

## Examples

To find upcoming work, run `list_job_statuses` and use one status per call to `list_jobs`. This example requests active jobs starting in January.

```json
{"status_id":2,"start_from":"2027-01-01","start_before":"2027-02-01"}
```

Use the returned `jobGuid` as `job_id` in `list_job_inspections` or `download_job_certificates`. The job detail action also accepts an external import ID. Job subresources require a GUID.

To look up one asset, call `find_equipment_by_barcode` with `{"barcode":"10021"}`. For a location register, use `get_client` to find a location GUID under `ClientLocations`. Then pass the GUID to `list_equipment` as `location_id`. For a site-wide change feed, use a timestamp instead.

```json
{"modified_since":"2026-12-01T00:00:00","page":1}
```

For `run_report`, use the exact report name configured in Core. Supply month and year together for monthly reports.

## Actions

The [action schemas](config.json) list all accepted fields, types and validation rules.

| Action | Inputs | Outputs | Behavior |
|---|---|---|---|
| `list_clients` | `modified_since` (optional) | `items` | Find clients, including inactive clients, optionally by last change. |
| `get_client` | `client_id` | `record` | Get the client and its locations, including the default location ID. |
| `get_client_location` | `client_location_id` | `record` | Get one client location by ID. |
| `list_equipment` | `location_id` (optional), `modified_since` (optional), `page` (optional) | `items`, `next_page` | List equipment, including archived items. Supply a location, a change timestamp or both. |
| `get_equipment` | `equipment_id` | `record` | Get an equipment item by ID. |
| `find_equipment_by_barcode` | `barcode` | `record` | Find the first exact barcode match on this site. |
| `count_equipment_by_location` | None | `items` | Count active equipment at each client location. |
| `list_equipment_types` | `modified_since` (optional) | `items` | Find equipment type IDs, optionally by last change. |
| `get_equipment_type` | `equipment_type_id` | `record` | Get an equipment type and its attribute definitions. |
| `list_inspections` | `modified_since`, `page` (optional) | `items`, `next_page` | List inspections modified since a UTC timestamp, including inactive records. |
| `get_inspection` | `inspection_id` | `record` | Get one inspection by ID. |
| `list_jobs` | `status_id`, `substatus_id` (optional), `technician_id` (optional), `branch_id` (optional), `start_from` (optional), `start_before` (optional), `completed_from` (optional), `completed_before` (optional), `approved_from` (optional), `approved_before` (optional), `modified_since` (optional), `page` (optional) | `items`, `next_page` | List jobs for one status. Filter by technician, branch, modification, start, completion or approval date. |
| `get_job` | `job_id` | `record` | Get one job by ID. |
| `list_job_inspections` | `job_id` | `items` | Retrieve all inspections including inactive ones for a job. |
| `list_job_parts` | `job_id` | `items` | Retrieve parts on active service lines for a job. |
| `list_job_service_records` | `job_id` | `items` | Retrieve all service records including inactive ones for a job. |
| `list_branches` | `modified_since` (optional) | `items` | List branches including inactive ones, optionally by last change. |
| `get_branch` | `branch_id` | `record` | Get one branch by ID. |
| `list_parts` | `modified_since` (optional) | `items` | List parts, optionally by last change. |
| `get_part` | `part_id` | `record` | Get one part by ID. |
| `list_users` | `active_only` (optional) | `items` | List site users and technician IDs. Includes inactive users by default. |
| `get_user` | `user_id` | `record` | Get one user by ID. |
| `list_user_groups` | None | `items` | List permission groups for this site. |
| `list_service_records` | `modified_since`, `page` (optional) | `items`, `next_page` | List service records modified since a UTC timestamp. |
| `get_service_record` | `service_record_id` | `record` | Get one service record by ID. |
| `list_job_statuses` | None | `items` | Check the connection and look up job statuses. |
| `list_inspection_intervals` | None | `items` | List inspection intervals including inactive ones. |
| `run_report` | `report_name`, `branch_id` (optional), `month` (optional), `year` (optional), `page` (optional), `page_size` (optional) | `items`, `next_page` | Run an existing report by exact name, optionally for one branch or month. |
| `download_inspection_certificate` | `inspection_id` | `files` | Download the PDF for one inspection. |
| `download_job_certificates` | `job_id` | `files`, optional `warning` | Download active inspection certificates for one job as a ZIP. Check `_errors.txt` for partial failures. |
| `download_certificates` | `from_date`, `to_date` | `files`, optional `warning` | Download a ZIP of active inspection certificates within an inclusive date range. Check `_errors.txt` for partial failures. |

## Troubleshooting

- For HTTP 400 check the site IDs, required filters, exact report name and date values. For 401 or 403 check account type, lockout and site. A missing record can also return HTTP 200 with a null body, which the action treats as an error.
- Core does not publish a numeric rate limit in its technical overview. Pause on 429. Retry certificate reads later on 502 or 503.
- Requests time out after 30 seconds. Each response is capped at 4 MiB before file encoding. Narrow filters, reduce report page size or download individual certificates if needed.
- The integration uses aiohttp directly for bounded binary and JSON responses. This prevents the SDK from decoding downloads as text or logging raw provider errors.

## Verification

Use Python 3.13+ with SDK 2.1.x. Run `hiveup validate core-inspection` and `hiveup test core-inspection` from the repository root. To run the read-only live tests in a separate virtual environment, set `CORE_INSPECTION_EMAIL` and `CORE_INSPECTION_PASSWORD` in the untracked root `.env`, then run

```sh
python -m pip install -r requirements-test.txt -r core-inspection/requirements.txt
python -m pytest core-inspection/tests/test_core_inspection_integration.py -m "integration and not destructive"
```

The suite uses active jobs and the last 30 days of inspections, equipment changes and service records for detail lookups. Tests skip if a sample is unavailable. To exercise `run_report`, set `CORE_INSPECTION_TEST_REPORT` to a report that needs no extra filters.

### Certificate tests (opt-in)

**Core can generate certificates on demand during downloads.** The read-only command above excludes these tests even when sample values are set. Using `-m integration` alone includes them.

To run certificate tests, use a dedicated test account and set only the variables for small, known samples in the untracked root `.env`. Each test skips when its variable is unset.

- `CORE_INSPECTION_TEST_INSPECTION_ID` downloads one inspection PDF.
- `CORE_INSPECTION_TEST_JOB_ID` downloads a ZIP for one job.
- `CORE_INSPECTION_TEST_CERTIFICATE_DATE` downloads a ZIP for one day (`YYYY-MM-DD`).

```sh
python -m pytest core-inspection/tests/test_core_inspection_integration.py -m "integration and destructive"
```

## Provider references

[Setup](https://www.coreinspection.com/docs/api-technical-reference) · [Requests and pagination](https://www.coreinspection.com/docs/api-general-structure) · [Fields](https://www.coreinspection.com/docs/api-object-definitions) · [Methods](https://www.coreinspection.com/docs/api-specific-methods) · [Swagger](https://api4.coreinspection.com/swagger/) · [Core logo](https://www.coreinspection.com/images/logo-icon.png)
