# CarJam

Look up New Zealand vehicles with your own CarJam Developer API key.

## Actions and charges

| Action | Charge | Purpose |
| --- | --- | --- |
| `get_vehicle` — Get Vehicle (Paid) | **Paid in production.** Free in the test environment. | Vehicle details, registration, WOF/COF and odometer data, with optional products. |
| `get_service_status` — Get Service Status (Not Paid) | **Not paid.** | Public CarJam, Motor Vehicle Register and PPSR availability. No vehicle search and no API key sent. |

Production vehicle queries charge the CarJam account associated with the user's API key.
Basic vehicle information is a paid component. PPSR and RUC history add charges.
Past-plate PPSR searches add a PPSR charge for each past plate searched.
Cached lookups and lookups that find no vehicle can also incur charges.
The total depends on requested products, volume, cache use and the user's agreement.
See [CarJam pricing](https://www.carjam.co.nz/dev/api-pricing/) for current NZD rates, excluding GST.
This integration does not estimate prices or charge through Autohive billing.

All optional products are off by default. There are no background queries or paid connection checks.
The service status action does not verify the API key, account balance, spending cap or product access.
The integration requires a configured connection for both actions because the SDK validates custom auth before execution.

## Authentication

1. Register on [CarJam](https://www.carjam.co.nz/dev/).
2. Apply for a Development Connection and wait for approval.
3. Generate a Developer API key.
4. Connect CarJam in Autohive and enter the key in **Developer API key**.
5. Select **production** for paid real data, or **test** for free test data.

The production environment is the default. Test requires a separate test membership,
approved Development Connection and test API key. See [Getting started](https://www.carjam.co.nz/dev/).
The test site uses the public HTTP Basic credentials `test` / `test`; the integration sends these automatically only to the test host.
An Account API key is not required because this integration does not purchase reports.
No OAuth scopes are requested.

The runtime auth envelope is `{"auth_type": "Custom", "credentials": {"api_key": "…", "environment": "test"}}`.
The integration uses direct `aiohttp` requests with query parameters for vehicle and product options on `/api/car/`.
It sends the API key as a form-encoded POST field in the request body, not in the URL. The vehicle reference documents GET parameters;
a non-billable invalid-key check also confirmed that this endpoint reads form-encoded POST keys.
Successful POST vehicle queries and all optional request flags were also checked with an approved test key.
Do not enable HTTP body logging. Keep keys on the server and in uncommitted `.env` files for local tests.
Review CarJam's [key security and monthly cap guidance](https://www.carjam.co.nz/dev/api-key-security/).

## Get Vehicle (Paid)

Required input: `plate`, a New Zealand registration plate or VIN. Letters become uppercase and spaces are removed.

| Optional input | Default | Effect |
| --- | --- | --- |
| `include_ppsr` | `false` | Adds a paid production PPSR money-owing check. |
| `include_past_plate_ppsr` | `false` | Adds one production PPSR charge per past plate. Requires `include_ppsr=true`. |
| `include_ruc_history` | `false` | Adds paid production RUC history where applicable. |
| `include_fuel_info` | `false` | Requests FuelSaver/Motfuel data where available as part of the paid lookup. |
| `include_warnings` | `false` | Requests recalls, write-off notices and other warnings where available. |
| `include_damage_warnings` | `false` | Requests fire, water and write-off data where available. |
| `use_cache` | `false` | Allows CarJam basic data up to one day old. Still paid in production. CarJam does not apply this setting to personalised plates. |

Examples:

```json
{"plate": "CBC193"}
```

```json
{"plate": "CBC193", "include_ppsr": true, "include_ruc_history": true}
```

`CBC193` was verified in CarJam's test environment. An arbitrary sample such as `ABC123`
can be absent from the test data even with a valid API key. Use a plate from CarJam's
test plates page if a test example is no longer available.

The result contains `vehicle_data`, `environment` and `attribution`.
`vehicle_data.idh` contains `vehicle`, `header` and `odometer_history`.
The `hidh` and other `h`-prefixed sections contain readable translations when available.
Optional sections include `ppsr`, `ppsr_details`, `money_owing`, `irh`, `hirh`, `motfuel`, `warnings` and `flood`.
Sections can be absent, empty, objects or arrays as returned by CarJam.
`charges.cents`, when returned, is the provider charge in **NZD cents**, not USD.
Dates retain CarJam's UNIX timestamps and coded values retain their provider meaning.
An unknown, possible or probable money-owing match is not a clear result.
Current-owner and ownership-history requests are disabled; owner sections are excluded from results.
Optional product sections are returned only when the caller requested that product.

## Get Service Status (Not Paid)

No inputs. Calls only `/api/availability/`, with no API key or vehicle identifier.
Returns the booleans `carjam`, `mvr`, `ppsr` and `alive`, plus `environment` and `attribution`.
`false` means the provider reports a service as unavailable; it does not mean a vehicle lookup failed.
This is not a paid PPSR search. A successful status check does not guarantee a later query will succeed.
XML is parsed with `defusedxml` to reject external entities.

## Errors and rate limits

CarJam can return API errors with HTTP `200`. The integration checks the response body.
It returns safe errors for invalid keys, provider failures, missing vehicles and invalid response shapes.
The provider code `err-motochek-plate-or-vin-not-found` identifies a missing plate or VIN,
not an API key, balance or account-access failure. In the test environment, choose a supported test plate.
This code is handled in both successful HTTP responses and HTTP error bodies.
Clear provider messages such as `Plate ABC123 does not exist.` or `Vehicle not found`
are also handled when the recognised code is absent. Generic errors remain separate.
The action reports that no vehicle was found for the supplied plate or VIN.
It does not return raw provider error text, request URLs or headers.
On `err-too-many-requests`, it waits two seconds and retries once. CarJam documents that this response is not charged.
Other application errors and HTTP `429` responses are not retried by this integration.
Vehicle queries use direct HTTP requests with transport retries disabled, without changing the caller's request configuration.
A network failure can occur after a request was charged. Check CarJam API usage before repeating an uncertain lookup.
Only the documented uncharged application-level throttle response is retried once.

The published limit is 30 requests per rolling 10 seconds per Development Connection, shared by all its API keys.
Keep workflow traffic below this limit. See [throttling](https://www.carjam.co.nz/dev:page?t=throttling).

## Data use and release requirement

Display **Data supplied by CarJam – carjam.co.nz** wherever results are shown.
Every successful result includes this attribution.

New Zealand vehicle data may be retained in customer history under these conditions:

1. Data stays in the history of the customer whose API key paid for the lookup. Only that customer's own users can access it.
2. Data is not used to answer another customer's requests or to train, fine-tune or evaluate any model.
3. Data is not copied into a shared store, index or dataset outside that customer's history.
4. Data is deleted when the customer deletes the history or closes their Autohive account.
5. These conditions cover New Zealand vehicle data only. Australian data must not be retained.
6. Registered-owner details and ownership history are excluded. The integration does not request them.
7. CarJam attribution is displayed wherever the data is displayed, including summaries and tables.

See [CarJam's API terms](https://www.carjam.co.nz/cms/developer-connection-api-terms-and-conditions/).
This integration creates no local vehicle-data cache or log. Platform controls must enforce
customer-only access, permitted storage, deletion and attribution. These requirements are not
guaranteed by the integration alone. Confirm the platform meets these conditions before production release.

### Integration-local privacy protection

SDK 2.1.0 can disclose HTTP error bodies, URLs, exception details and rejected validation values.
CarJam avoids these paths without changing the SDK or other integrations.

Both actions use direct `aiohttp` requests. The transport does not log request URLs,
response bodies, headers or exception details. It replaces transport and parsing exceptions
with fixed messages and removes their original exception chains. Redirects are disabled,
TLS verification stays enabled, and each request closes its own session.
CarJam JSON error bodies are parsed for provider-code handling, including HTTP 200 application errors,
but raw provider text is never returned in error messages.
The transport disables aiohttp 3.x connection replay through `_retry_connection` and fails before
sending if that control is unavailable. No SDK transport retries run.

`CarJamIntegration` keeps the SDK's authentication, input and output validation rules.
Before returning a validation failure, it replaces the SDK message with a fixed message
for the failure source. Rejected values, unexpected field names and unknown action names
are excluded. Valid actions and validation sources retain the SDK result contract.
No global logging, stdout or SDK functions are patched.

`tests/test_carjam_sdk_privacy_unit.py` checks both actions with synthetic private markers.
Transport failures and authentication, input and output validation failures must exclude
those markers from returned errors, stdout, stderr and logs. These tests pass normally;
there are no privacy expected-failure markers.
These protections do not change Autohive platform retention or the CarJam data-use requirements above.

## Development and tests

Requires Python 3.13+ and released SDK `~=2.1.0`. Use the repository's shared pytest configuration.

From the repository root:

```bash
hiveup --version
hiveup validate carjam
hiveup test carjam
```

For PR work, add `--base-ref <actual-fetched-target-ref>` to validation.
Without a base ref, history-aware README and version checks are skipped.

Prepare a separate integration test environment:

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements-test.txt -r carjam/requirements.txt
.venv/Scripts/python.exe -m pytest carjam/tests/test_carjam_integration.py -m "integration and not destructive"
```

On Linux/macOS, use `.venv/bin/python` instead of `.venv/Scripts/python.exe`.
Set these variables in an uncommitted root `.env`; blank templates are in root `.env.example`:

- `CARJAM_TEST_API_KEY`: key from an approved **test** Development Connection.
- `CARJAM_TEST_PLATE`: plate from `https://test.carjam.co.nz/?testplates=1`.

TeamCity uses the public test plate `CBC193`, which CarJam lists with a VIN on its test plates page.
The plate is set directly in `tests/teamcity.env`. The API key uses an `ah:secret` marker and
the SSM path `/integration-testing/carjam/CARJAM_TEST_API_KEY` in management `us-east-1`.
[Infra PR #430](https://github.com/Autohive-AI/autohive_infra/pull/430) adds the placeholder parameter.
After deployment, replace the placeholder in SSM with an approved free test-environment API key.

The public production status test needs no real credential and makes no paid query.
Vehicle tests always use the free test host and skip if credentials or a test plate are absent.
Offline tests use synthetic data based on documented field names; no live vehicle results are stored as fixtures.
The icon is the official [CarJam favicon](https://www.carjam.co.nz/favicon.png), resized to 512×512.

## API references

- [Vehicle queries](https://www.carjam.co.nz/dev/vehicle-queries/)
- [Service availability](https://www.carjam.co.nz/dev:page?t=availability)
- [Rate limits](https://www.carjam.co.nz/dev:page?t=throttling)
- [Pricing](https://www.carjam.co.nz/dev/api-pricing/)
