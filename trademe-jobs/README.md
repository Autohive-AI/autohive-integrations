# Trade Me Jobs

Employer account setup, position reads, catalogue lookups and validation using Trade Me Jobs.
It contains nine actions. Draft saving, publishing, live updates, relisting and
creating similar positions have been removed from this build. They are not
necessary for testing the working setup/read/validation scope. This build does
not create or manage live job ads and should not be described as a complete
job-listing integration.

## Setup and authentication

Connect using custom OAuth 1.0a authentication with four production credentials:
consumer_key, consumer_secret, access_token and access_token_secret. There is no
Environment field. Normal Autohive connections always use https://api.trademe.co.nz.
Use credentials from an approved production application and authorised member.
Existing sandbox credentials must be replaced before using a normal connection;
any old stored environment field is ignored.

Automated live tests use the four TRADEME_JOBS_* sandbox credentials and explicitly
set internal ExecutionContext metadata `trademe_jobs_sandbox=True`. That test-only
flag selects https://api.tmsandbox.co.nz; it is not a customer auth or action input.
Tests never infer routing from credentials, machine environment or a global setting.
The local PIN helper still provisions sandbox credentials for those tests only.
Install the SDK dependency from requirements.txt; deployment bundles must include runtime dependencies.

## Actions

| Action | Purpose |
| --- | --- |
| list_positions | One page of positions with optional page, rows, archived, current and company_id filters. |
| get_position | Retrieve an accessible existing position by position_id. Retained as a core read operation; live verification needs a position fixture. |
| list_companies | Read the member's Jobs companies. |
| create_company | Required company_name. Creates a company or returns the existing one. This saves immediately; there is no dry run. |
| get_job_listing_options | Read employment types, durations, pay types and application modes. |
| get_job_categories | Read Jobs categories. |
| get_job_locations | Read regions, districts and suburbs. |
| list_position_packages | Read live package tiers/prices; optional category_id, position_id, return_metadata. Does not purchase. |
| validate_position | Always dry-run a new or existing position request. Never saves a position or publishes. |

All successful outputs include connection.environment and connection.api_host so
the destination can be verified without revealing credentials. HTTP errors show
status and destination, plus selected sanitised validation fields for 400/403.
Raw bodies, Request URLs and headers are not exposed. Request text values and
credentials are redacted from displayed validation details.

## Position validation

Provide title for a new position, or position_id for an existing one. Optional
fields are company_name, category_ids (one), district_ids, pay_type, pay_min,
pay_max, employment_type, employment_duration_type, is_entry_level,
is_work_from_home, position_listings and published_state (Draft/External).
Existing writable values are preserved when omitted. Validation always sends
`dry_run=true` with no save switch.

position_listings contains one ad object with Trade Me field names:
ShortDescription, ReferenceId (maximum 20 characters), PayAndBenefits (maximum
50 characters), ContactDetails, Descriptions, Promotions, PhotoIds, VideoKey and
SalaryOptIn. ContactDetails accepts ContactName, PreferredApplicationMethod,
EmailAddress, ApplicationUrl and PhoneNumbers. Use the catalogue's Value codes
rather than display labels. Descriptions accepts Type/Text objects, but accepted
Type literals are not documented; omit unless Trade Me confirms a value.

Use the live package response's numeric Tier and DisplayName together. Do not
hard-code the public reference's package names: sandbox tier 1 was labelled Basic,
while the static schema labels it Bronze. Default fee estimates and explicitly
selected package pricing need not match. No fee is charged by validation.

The consolidated rich-payload failures were reproduced as:
- ReferenceId longer than 20 characters.
- PayAndBenefits longer than 50 characters.
After shortening both, the same richer draft validation passed in the sandbox.
This is not complete-ad validation: Descriptions.Type remains unconfirmed.

## Verification

73 mocked tests pass, with 100% statement coverage of the integration module. Live sandbox checks passed for list_positions,
list_companies, get_job_listing_options, get_job_categories, get_job_locations,
list_position_packages and the corrected rich validate_position request.
Create Company succeeded during sandbox testing; subsequent calls
returned it. Get Position remains without an accessible fixture. Removed write
actions are not claimed as verified. No positions were saved or published in the
consolidated diagnostic pass.

The sandbox API previously returned `Cannot currently save draft positions` for
an actual Draft save. That restriction is why draft saving is not exposed here.

```powershell
hiveup validate --base-ref origin/master trademe-jobs
hiveup test trademe-jobs
```

## Safe test workflow

In the sandbox live-test harness, run List Companies, List Positions, Get Job Listing
Options, Get Job Categories, Get Job Locations and List Position Packages. Confirm
each response reports connection.environment=sandbox. Run Get Position only if a
position exists. Validate Position with title "Autohive sandbox test" and optionally
ReferenceId "AH-SANDBOX-TEST" and PayAndBenefits "NZD 80k-100k; synthetic test only"
inside position_listings. Validation must remain dry-run. Report passed, failed or
blocked and full available errors, without credentials. No position saves,
publication or purchases. Create Company is optional if a company already exists.

## References

https://developer.trademe.co.nz/api-reference/api-index
https://developer.trademe.co.nz/api-reference/job-position-methods/create-a-job-position
https://developer.trademe.co.nz/api-overview/authentication
Jobs support: api-jobs@trademe.co.nz.

## Requirements and authentication setup

Python 3.13+ and autohive-integrations-sdk~=2.1.0 are required. Register an approved production application for customer connections.
Register a separate sandbox application for the live-test harness. For the optional local PIN helper select
Client, then run `python trademe-jobs/tests/authorize_sandbox.py`. The helper requests
MyTradeMeRead and MyTradeMeWrite and saves TRADEME_JOBS_* credentials in the ignored
repository-root .env. Alternatively use the official token generator. Never supply
your Trade Me password to this integration. Read permission is used for employer
positions and companies; write permission is needed for company creation and
validation POST requests.

List actions return one page; increase page explicitly. An empty result can have
PageSize zero. SDK 2.1.0 retries transient network errors up to three times by default
(up to four transport attempts per request). The integration adds no retry loop. HTTP 429 is surfaced for callers
to retry later; authenticated calls are subject to provider rate limits.

Run credentialed read/validation tests separately from offline unit tests:

```powershell
python -m pytest trademe-jobs/tests/test_trademe_jobs_integration.py -m "integration and not destructive"
```

Tests are pinned to sandbox. Create Company is excluded from automated live tests
because it changes persistent account setup and the documented API has no matching
company-delete operation. It was tested manually in the sandbox. Get Position needs
a pre-existing accessible position and skips when none exist.

## CI secrets

`tests/teamcity.env` uses `ah:secret` for the four TRADEME_JOBS_* credentials.
Configure those exact variable names in the CI secret store for `trademe-jobs`,
using sandbox credentials. CI live tests are pinned to the sandbox. The markers
contain no real credentials and do not use a CI Autohive connection lookup.
