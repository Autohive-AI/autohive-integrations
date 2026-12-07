# Trade Me for Sellers

Read your Trade Me account details, seller listings, and residential property
sale and rental listings. This integration has nine read-only actions. The five
account and seller actions require `MyTradeMeRead`. The four property actions
do not require an additional OAuth permission. All actions use the configured
OAuth 1.0a connection.

Only the sandbox has been verified. Production URLs can be selected, but no
production application or production credentials have been tested. Treat this
version as a sandbox test integration. Property sale search, rental search, and
location lookup have passed live sandbox tests. Property listing details and
seller-filter live tests still require suitable sandbox fixture IDs.

| Action | Inputs | Output |
| --- | --- | --- |
| `get_profile` | None | `profile`: member summary with Trade Me field names |
| `list_selling_items` | Optional `filter`, `page`, `rows` | `items`, `total_count`, `page`, `page_size` |
| `list_sold_items` | Optional `filter`, `page`, `rows` | Same page fields; each item is a sale |
| `list_unsold_items` | Optional `filter`, `page`, `rows` | Same page fields |
| `get_selling_listing` | Required positive integer `listing_id` | `listing`: seller editing details |
| `search_residential_properties` | Optional search filters, `member_listing`, `page`, `rows` | `items`, `total_count`, `total_count_truncated`, `page`, `page_size` |
| `search_rental_properties` | Same filters; optional `pets_ok`, `available_now` | Same search page fields |
| `get_property_listing` | Required positive integer `listing_id` | `listing`: property details; ownership is not required |
| `get_property_locations` | Optional positive integer `region`, `district` | `locations`: regions with nested districts and suburbs |

List actions return one page. The default page is 1. The default page size is 50.
This integration limits `rows` to 100. Increase `page` for more results. Use
`total_count` and the returned items to decide when to stop. Do not treat an
empty page as an API error. Trade Me can return a null `List`; the integration
returns an empty array in that case.

Active listings use `All` by default. Other filters are `ClosingToday`,
`ListingsWithBids`, `ReserveMet`, `ReserveNotMet`, and `UnansweredQuestions`.
Sold and unsold lists use `Last45Days` by default. See `config.json` for their
supported time and status filters. Sold items can contain several sales for
one listing. Keep each sale; do not remove entries with the same `ListingId`.
Dates and provider field names remain in the Trade Me response format.

## Property actions

Both searches include all listings available to the application by default.
Set `member_listing` to a seller's member ID to search only that seller's
listings. Omit it or use `0` for all sellers. This is a member ID, not a listing
ID. Use the connected account's member ID to search your own listings.

Common filters are `search_string`, `region`, `district`, `suburb`,
`member_listing`, `price_min`, `price_max`, `bedrooms_min`, `bedrooms_max`,
`bathrooms_min`, `bathrooms_max`, `property_type`, and `sort_order`. `suburb`
accepts one ID or a comma-separated string such as `"1234,5678"`. Location IDs
must come from the property location hierarchy, not the account's region list.
Prices are whole NZD; rental prices are weekly rent. Minimum values must not
exceed maximum values. Use `0` bedrooms for a studio.

Trade Me can adjust residential sale price filters to its supported price
steps. An unsupported minimum can become NZD 1,000; an unsupported maximum can
remove the upper limit. Check returned prices when exact price bounds matter.
See the residential search API's `price_min` and `price_max` documentation.

`property_type` accepts one type. Sale types are `Apartment`, `House`, `Section`,
`Townhouse`, `Unit`, `Dwelling`, and `BareLand`. Rental types are `Apartment`,
`CarPark`, `House`, `Townhouse`, and `Unit`. Sort orders are `Default`, `PriceAsc`,
`PriceDesc`, and `ExpiryDesc` (latest listings). Default sorting places featured
listings first. Rentals also accept `pets_ok` and `available_now` booleans.

Searches return one page, with `page=1` and `rows=50` by default. This integration
limits `rows` to 100. Increase `page` to retrieve another page. A null `List`
becomes an empty array. `total_count_truncated=true` means Trade Me capped the
reported total count. Restricted listings can be excluded from search results.

`get_property_listing` calls the general listing-details endpoint and checks
`AreaOfBusiness` for Property. It returns an error for a different or unspecified
area of business. It sets `increment_view_count=false`. The response retains
provider fields, including photos, descriptions, contacts, and open homes where
available. The existing `get_selling_listing` still reads owner-only editing data.

`get_property_locations` returns the region hierarchy with `LocalityId`, nested
`DistrictId`, and nested `SuburbId` values. Optional region and district filters
are applied locally after one API request. An unmatched filter returns an empty
array. Listing counts are not requested because Trade Me documents that option
as unavailable.

Example inputs:

```json
{"member_listing": 123456, "bedrooms_min": 2, "property_type": "House", "page": 1, "rows": 20}
```

The member ID above is an example. Use an actual seller member ID.

## Connect your sandbox account

1. Sign in at [Trade Me Sandbox](https://www.tmsandbox.co.nz).
2. Open **My Trade Me > Settings > API Applications**. Register an application.
   Use a name such as `Autohive local testing`. Use a description that explains
   that the app reads your account and seller listings. Under **Application
   type**, select **Client**. This enables the out-of-band PIN flow. The
   **Browser** option requires an HTTPS callback URL and does not match the local
   tool. Leave callback domains blank. Sandbox applications get automatic approval.
3. Keep the **Consumer key** and **Consumer secret** from the application page.
   These are API credentials. Your account password is not used by the code.
4. From this repository root, prepare Python 3.13 and the test tools:

   ```powershell
   uv venv --python 3.13 .venv
   uv pip install --python .venv/Scripts/python.exe -r requirements-test.txt -r trademe/requirements.txt
   ```

   If `.venv` already exists, use it and skip the first command.

5. Run the local authorization tool:

   ```powershell
   .venv/Scripts/python.exe trademe/tests/authorize_sandbox.py
   ```

   Enter the consumer key and secret at the hidden prompts. Open the URL that
   the tool prints. Sign in to your sandbox account. Select **Allow** for
   `MyTradeMeRead`. Enter the seven-digit PIN in the terminal. The tool exchanges
   the PIN for an access token and secret. It saves these four values in the
   repository root `.env`. It preserves other settings in that file.

6. Keep `.env` local. Git ignores it. Do not send credentials in chat or commit
   them. When the file is ready, local tests can use it without more login steps.
7. Optional: create a test listing on the sandbox website. Set
   `TRADEME_TEST_LISTING_ID` in root `.env` to its numeric ID. The listing must
   belong to the account that approved the application. The listing detail
   test skips if this value is missing.
8. Run the read-only live tests:

   ```powershell
   .venv/Scripts/python.exe -m pytest trademe/tests/test_trademe_integration.py -m "integration and not destructive" -v
   ```

The official [OAuth token generator](https://developer.trademe.co.nz/api-overview/authentication)
is an alternative to the local tool. Select **Sandbox** and only
`MyTradeMeRead`. Save the four values in root `.env` with these names:

```dotenv
TRADEME_CONSUMER_KEY=
TRADEME_CONSUMER_SECRET=
TRADEME_ACCESS_TOKEN=
TRADEME_ACCESS_TOKEN_SECRET=
TRADEME_TEST_LISTING_ID=
```

## Autohive connection

The integration uses custom authentication because Trade Me uses OAuth 1.0a.
Supply `consumer_key`, `consumer_secret`, `access_token`, and
`access_token_secret`. Set `environment` to `sandbox` or `production` in any letter case (for example, `Sandbox`). If omitted,
the environment is `sandbox`. Host URLs are fixed by the integration.

The Autohive connection form requires manual entry of all four credentials.
Enter `sandbox` in the Environment field if the form does not show a default.
The local `.env` file is not imported into Autohive. This version does not add
platform OAuth 1.0a support or a browser sign-in flow to Autohive.

Requests use OAuth `PLAINTEXT` signatures over HTTPS, as supported by Trade Me.
Each secret is percent-encoded before the signing key is built. The full signing
key is then encoded for the Authorization header.

## Limits and errors

- Trade Me documents a limit of 1,000 authenticated calls per hour per application
  per member. HTTP 429 returns an error. The integration does not loop or retry
  automatically.
- HTTP 401 or 403: check all four credentials, the environment, and the
  permissions required by the action. Also check application approval for the
  selected API. Sandbox credentials cannot access production.
- HTTP 400: check inputs and listing ownership. Seller listing details require
  the connected account to own the listing.
- Production requires a separate application and Trade Me approval. Marketplace
  API access is limited to in-trade sellers. Confirm your use case with Trade Me
  before production use. Confirm property use and access separately with the
  Property API team at `api@trademe.co.nz`; Marketplace approval does not establish
  property approval.
- Listing creation, updates, bidding, and buying are outside this first version.

## Validation

Install HiveUp with Python 3.13+ using the
[Tooling local-build installation instructions](https://github.com/Autohive-AI/autohive-integrations-tooling#install-hiveup-from-a-local-build).
Run these commands from the repository root. HiveUp uses isolated environments
with this integration's dependencies. The validation command includes unit tests.

```powershell
hiveup validate --base-ref origin/master trademe
hiveup test trademe
```

Unit tests use mocked responses. Live tests use the SDK HTTP client and always
target the sandbox. They skip when credentials are missing. On 26 November 2026,
the profile and three seller list tests passed against the sandbox. The seller
listing detail test skipped because no test listing ID was set.

TeamCity reads the four sandbox credentials from `tests/teamcity.env` through
`ah:secret`. Store their values in management SSM under
`/integration-testing/trademe/<ENV_VAR>`, using the variable names in that file.
These credentials are separate from the production custom auth connection.
The infrastructure parameters start with placeholder values. Replace them with
dedicated sandbox credentials before expecting live tests to pass. Optional
fixture IDs remain commented out until suitable sandbox records are available.

Property unit tests cover search filters (including `member_listing`), paging,
empty results, count truncation, range validation, property type checks, location
filtering, and API errors. Property live tests always use the sandbox. They skip
when credentials are missing. Optional root `.env` settings are
`TRADEME_TEST_PROPERTY_LISTING_ID` for an accessible property and
`TRADEME_TEST_PROPERTY_MEMBER_ID` for seller-filter tests. The property listing
does not need to belong to the connected account. Search results may be empty;
an empty result does not prove a seller has property listings.
Seller-filter live tests read each result's property details and check
`Member.MemberId` against the requested seller. Empty results or hidden owner IDs
cause a skip because ownership cannot be verified. A different owner ID causes
a failure, including when another result has a hidden owner ID.

On 8 December 2026, property sale search, rental search, and location lookup
passed against the sandbox with the existing seller integration credentials.
The two seller-filter tests and the property listing-detail test skipped because
their optional fixture IDs were not set.

## Official references

- [Register an application](https://developer.trademe.co.nz/api-overview/registering-an-application)
- [Sandbox environment](https://developer.trademe.co.nz/api-overview/sandbox-environment)
- [Authorization](https://developer.trademe.co.nz/api-overview/authorisation)
- [PIN authorization flow](https://developer.trademe.co.nz/api-overview/authentication/example-plaintext-workflow)
- [Profile](https://developer.trademe.co.nz/api-reference/my-trade-me-methods/retrieve-your-profile-information)
- [Active listings](https://developer.trademe.co.nz/api-reference/my-trade-me-methods/retrieve-your-items-currently-for-sale)
- [Sold items](https://developer.trademe.co.nz/api-reference/my-trade-me-methods/retrieve-your-sold-items)
- [Unsold items](https://developer.trademe.co.nz/api-reference/my-trade-me-methods/retrieve-your-unsold-items)
- [Seller listing details](https://developer.trademe.co.nz/api-reference/selling-methods/retrieve-the-details-of-a-single-listing)
- [Rate limits](https://developer.trademe.co.nz/api-overview/rate-limiting)
- [Residential property search](https://developer.trademe.co.nz/api-reference/search-methods/residential-search)
- [Rental property search](https://developer.trademe.co.nz/api-reference/search-methods/rental-search)
- [Listing details](https://developer.trademe.co.nz/api-reference/listing-methods/retrieve-the-details-of-a-single-listing)
- [Property locations](https://developer.trademe.co.nz/api-reference/catalogue-methods/retrieve-property-jobs-and-services-localities)
