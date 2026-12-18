# HubSpot CRM Integration for Autohive

Comprehensive HubSpot CRM integration for managing contacts, companies, deals, support tickets, marketing emails, and campaigns with advanced pipeline analytics and UTC date handling.

## Description

This integration provides complete access to HubSpot CRM and Marketing functionality through Autohive, enabling users to manage their entire customer relationship lifecycle and marketing operations. It supports comprehensive CRUD operations across all major CRM objects including contacts, companies, deals, tickets, and conversations, plus read access to marketing emails and campaigns. The integration features UTC date handling, pagination support, specialized rate limiting for high-volume operations, and association reads that include labels.

Key features include:
- Complete contact management with email conversation history
- Company management with comprehensive property support
- Advanced deal pipeline management with UTC date handling
- Support ticket management with conversation threading
- LinkedIn message logging - Log LinkedIn messages on up to 100 contacts at once (for example, accepted connection requests), and create or update contacts in bulk by email
- Call and meeting transcript access - Retrieve transcripts and notes from calls and meetings (including Google Meet recordings saved to HubSpot)
- Marketing emails - List and retrieve marketing emails
- Campaigns - Browse marketing campaigns and their associated content
- Associations - Retrieve all related objects (companies, deals, tickets, etc.) for any contact, company, or deal, with their association labels, and link records with a label such as "Architect"
- Intelligent pagination and rate limiting for large datasets
- Comprehensive search and filtering capabilities
- Real-time conversation management for customer support
- Lists/segments management with member exports and static-list membership updates

This integration interacts with HubSpot's CRM v3 API, the 2026-09 CRM objects and associations APIs, Marketing v3 API (emails and campaigns), and Conversations API, providing robust error handling, UTC date formatting, and optimized performance for large-scale operations.

## Setup & Authentication

The integration uses HubSpot's OAuth 2.0 platform authentication. No manual API key configuration is required - authentication is handled automatically through Autohive's platform integration system.

**Requested Scopes:**
The integration automatically requests the following HubSpot permissions:
- `conversations.read` - Read access to conversation threads
- `crm.objects.companies.read` - Read access to company records
- `crm.objects.companies.write` - Write access to company records
- `crm.objects.contacts.read` - Read access to contact records
- `crm.objects.contacts.write` - Write access to contact records
- `crm.objects.deals.read` - Read access to deal records
- `crm.objects.deals.write` - Write access to deal records
- `crm.objects.leads.read` - List, get, search and batch read Lead records
- `crm.objects.leads.write` - Create, update, archive, merge and manage Lead associations
- `crm.objects.owners.read` - Read access to owner information
- `crm.lists.read` - Read access to lists/segments and their memberships
- `crm.lists.write` - Add or remove contacts from manual or snapshot lists
- `crm.objects.tickets.read` - Read ticket records
- `crm.objects.tickets.write` - Create and update ticket records
- `tickets` - Legacy ticket access, retained during the OAuth app migration
- `sales-email-read` - Read access to sales email data
- `oauth` - OAuth authentication
- `content` - Read access to marketing emails and content
- `marketing.campaigns.read` - Read access to marketing campaigns and performance data
- `crm.objects.custom.read` - Read custom object records (Enterprise only)
- `crm.schemas.custom.read` - Discover custom object schemas (Enterprise only)
- `crm.objects.line_items.read` - Read line items
- `crm.objects.quotes.read` - Read quotes
- `crm.objects.products.read` - Read products
- `crm.extensions_calling_transcripts.read` - Read access to call and meeting transcripts (required for Google Meet transcript retrieval)

Autohive's HubSpot authorization flow sends `oauth` as required and other scopes
as optional, so portals without Enterprise features can still connect. The
HubSpot app and Autohive auth-provider settings must include these optional
scopes before deployment. Existing connections must reconnect to grant newly
requested scopes; requesting them does not upgrade an existing token. Missing
grants return provider permission errors when the relevant action is called.

**Setup Steps:**
1. Configure the HubSpot integration in your Autohive platform
2. Authorize the integration through HubSpot's OAuth flow
3. Grant the required permissions when prompted
4. The integration will automatically handle token management and refresh

## Efficient reads and upgrade notes

Task associations and call transcripts are now opt-in. Existing workflows that
read those fields must set `include_associations: true` or
`include_transcripts: true`. List-member reads now default to 50 members; follow
`after` while `has_more` is true, or supply an explicit larger export limit.
Deal searches read one page unless `fetch_all` is true. Select only needed
properties and use `limit: 1` with `total_matching` for deal/task counts.

Ticket search, ticket-to-thread lookup, ticket create/update, generic CRM reads,
properties, schemas and association helpers use HubSpot's 2026-09 CRM endpoints.
Conversation messages continue to use the Conversations API and require
`conversations.read` in addition to permission to read the ticket. Endpoint
updates do not grant OAuth permissions; the HubSpot app and auth-provider DB
control requested scopes. Keep the legacy `tickets` scope during the migration.

## Actions

This integration provides comprehensive actions covering complete CRUD operations for all major HubSpot CRM modules including note management, lists/segments management, associations and labels, custom properties discovery, and marketing functionality (emails and campaigns with performance analytics):

### Contact Management

#### Action: `get_contact`
- **Description:** Retrieve a HubSpot contact by ID or email address
- **Inputs:**
  - `contact_id` (optional): HubSpot contact ID, e.g. from a task's or deal's associations. Takes precedence over `email`
  - `email` (optional): Email address of the contact, when the ID isn't known
  - `properties` (optional): Properties to return, including custom ones (default: email, firstname, lastname, phone, company, jobtitle)
- **Outputs:** `contact` with `id` and `properties`. One of `contact_id` or `email` is required

#### Action: `create_contact`
- **Description:** Creates a new contact in HubSpot CRM
- **Inputs:**
  - `properties` (required): Contact properties object containing:
    - `email`: Contact email address (recommended)
    - `firstname`: Contact first name
    - `lastname`: Contact last name
    - `phone`: Phone number
    - `company`: Company name
    - `jobtitle`: Job title
- **Outputs:** Created contact object with `id` and contact details

#### Action: `upsert_contacts`
- **Description:** Create or update up to 100 contacts in one call, matched on email. Existing contacts are updated instead of duplicated, so this is the step to run before `log_linkedin_messages` for people who aren't in HubSpot yet.
- **Inputs:**
  - `contacts` (required): 1–100 rows, each with:
    - `email` (required): Used to match an existing contact. Each contact may appear only once per call: repeating an email, or passing two emails of the same contact (for example its primary and an additional email), rejects the call before anything is written
    - `first_name`, `last_name` (optional)
    - `properties` (optional): Other contact properties by internal name, e.g. `{"jobtitle": "CTO"}`. `null` or `""` clears a value and a list sets multi-select options. `email` is ignored here: it only identifies the contact, so this action never changes a contact's primary email
- **Outputs:**
  - `results`: One row per input with `row_index`, `email`, `status` (`created`, `updated`, or `failed`), `contact_id`, and `error`. A row is `failed` when HubSpot rejected it or didn't say which contact it matched; retrying is safe
  - `created`, `updated`, `failed`: Counts
  - `success`: `true` when no rows failed
- **Note:** People without an email address can't be matched or created by this action. The emails are looked up before anything is written; if HubSpot can't confirm them, nothing is written and the call fails, and retrying is safe. Uses HubSpot's [contacts batch upsert](https://developers.hubspot.com/docs/api-reference/crm-contacts-v3/batch/post-crm-v3-objects-contacts-batch-upsert) endpoint.

#### Action: `get_contact_emails`
- **Description:** Retrieve a contact's most recent logged emails, newest first, in one search request
- **Inputs:**
  - `contact_id` (required): Internal object ID of the contact
  - `email_limit` (optional): Maximum number of recent emails to retrieve (default: 5, max: 20)
- **Outputs:** `contact_id`, `recent_emails` (with UTC timestamps), and `email_summary`

#### Action: `update_contact`
- **Description:** Updates an existing contact's information
- **Inputs:**
  - `contact_id` (required): Internal object ID of the contact
  - `properties` (required): Contact properties to update
- **Outputs:** Updated contact object

#### Action: `search_contacts`
- **Description:** Search contacts using text queries across contact properties
- **Inputs:**
  - `query` (required): Search query string
  - `limit` (optional): Maximum number of results (default: 100, max: 100)
- **Outputs:** Array of matching contact objects

#### Action: `add_contact_to_list`
- **Description:** Add a contact to a manual or snapshot HubSpot list
- **Inputs:**
  - `list_id` (required): HubSpot list ID
  - `contact_id` (required): Contact ID to add to the list
- **Outputs:** Record IDs added to the list, missing from the account, or removed by the membership update. HubSpot omits result arrays that have no values.
- **Required scopes:** `crm.lists.read` and `crm.lists.write`
- **Limitation:** Dynamic lists calculate membership from filters and cannot be updated directly

#### Action: `remove_contact_from_list`
- **Description:** Remove a contact from a manual or snapshot HubSpot list
- **Inputs:**
  - `list_id` (required): HubSpot list ID
  - `contact_id` (required): Contact ID to remove from the list
- **Outputs:** Record IDs removed from the list or missing from the account. HubSpot may omit result arrays that have no values.
- **Required scopes:** `crm.lists.read` and `crm.lists.write`
- **Limitation:** Dynamic lists calculate membership from filters and cannot be updated directly
- **API:** [Remove records from a list](https://developers.hubspot.com/docs/api-reference/latest/crm/lists/guide#remove-records-from-an-existing-list)

#### Action: `get_recent_contacts`
- **Description:** Retrieve the most recently created contacts, newest first
- **Inputs:**
  - `limit` (optional): Number of contacts to retrieve (default: 100, max: 100)
- **Outputs:** Array of recent contacts with pagination metadata

### Lead Management

[HubSpot Lead records](https://developers.hubspot.com/docs/api-reference/latest/crm/objects/leads/guide) require Sales Hub Professional or Enterprise with Leads enabled. Reconnect HubSpot to authorize the Lead scopes.

| Action | Inputs and result |
| --- | --- |
| `list_leads` | Returns a page of Leads and the next `after` cursor, or null at the end. Optionally request properties, property history, associations or archived records. |
| `get_lead` | Fetches a Lead by record ID, with the same record options as List Leads. |
| `create_lead` | Creates a Lead from a name, an existing contact ID and optional properties. |
| `update_lead` | Updates the supplied properties on one Lead. |
| `delete_lead`, `archive_lead` | Moves a Lead to HubSpot's recycling bin. |
| `merge_leads` | Unsupported by HubSpot. Retained for compatibility; returns a clear error without making an API request. Update or archive duplicate Leads instead. |
| `batch_create_leads`, `batch_update_leads`, `batch_delete_leads`, `batch_archive_leads` | Creates, updates or archives up to 100 Leads. Batch create and update return HubSpot's results and any per-record errors. |
| `remove_lead_association` | Removes only the specified association type using the [association label removal API](https://developers.hubspot.com/docs/api-reference/latest/crm/associations/associate-records/guide#remove-associations-with-specific-labels). Other labels remain unless the default unlabeled type is removed. Removing the last primary association deletes the Lead in HubSpot. |

Live Lead cleanup tests skip by default. With a dedicated Lead-enabled test account,
set `HUBSPOT_RUN_LEAD_TESTS=1` and run
`pytest hubspot/tests/test_hubspot_integration.py -m integration -k TestLeadCleanup --run-hubspot-destructive`.
Writes also require the existing `--run-hubspot-destructive` flag.

Delete Lead and Batch Delete Leads require the existing `crm.objects.leads.write` scope. Deletion moves records to HubSpot’s recycling bin, where they can be restored.

Use internal property names and string values for writes. An empty string clears a property.
For batch create and update, inspect the returned status and errors before retrying. HubSpot can return partial success.
Use `object_type: leads` with `search_crm_objects`, `get_crm_objects` for batch reads, and `get_object_properties`.
Use `get_association_labels` and `create_association` to find association types and link existing Lead records.

### Note Management (Engagements)

#### Action: `create_note`
- **Description:** Create a new note and associate it with contacts, companies, or deals
- **Inputs:**
  - `note_body` (required): The content/body of the note
  - `contact_id` (optional): Contact ID to associate the note with
  - `company_id` (optional): Company ID to associate the note with
  - `deal_id` (optional): Deal ID to associate the note with
  - `associations` (optional): HubSpot associations array (native `to` / `types` format) for linking to other records, e.g. a ticket (type ID 228)
  - `timestamp` (optional): Custom timestamp in milliseconds (defaults to current time)
- **Outputs:**
  - `note`: The created note object with HubSpot properties
  - `success`: Boolean indicating creation status
  - `message`: Success or error message
- **Note:** You can associate a single note with multiple objects (contact, company, and deal) simultaneously

#### Action: `update_note`
- **Description:** Update an existing note's content or properties
- **Inputs:**
  - `note_id` (required): The ID of the note to update
  - `note_body` (optional): New content for the note
  - `timestamp` (optional): New timestamp in milliseconds
  - `additional_properties` (optional): Other note properties to update
- **Outputs:**
  - `note`: The updated note object
  - `success`: Boolean indicating update status
  - `updated_properties`: Properties that were modified
  - `message`: Success or error message

#### Action: `delete_note`
- **Description:** Permanently delete a note from HubSpot
- **Inputs:**
  - `note_id` (required): The ID of the note to delete
- **Outputs:**
  - `success`: Boolean indicating deletion status
  - `note_id`: The ID of the deleted note
  - `message`: Success or error message

#### Action: `get_contact_notes`
- **Description:** Retrieve a contact's notes, newest first
- **Inputs:**
  - `contact_id` (required): The contact ID to retrieve notes for
  - `limit` (optional): Notes per page (default: 100, max: 200)
  - `properties` (optional): Array of note properties to retrieve
  - `after` (optional): The `after` value from the previous page, to get older notes
- **Outputs:**
  - `notes`: Array of note objects with timestamps converted to UTC strings
  - `total`: Number of notes on this page
  - `total_matching`: Number of notes on the contact across all pages
  - `has_more` / `after`: Whether there are older notes, and the cursor to get them
  - `contact_id`: The contact ID that was queried

#### Action: `get_company_notes`
- **Description:** Retrieve a company's notes, newest first
- **Inputs:**
  - `company_id` (required): The company ID to retrieve notes for
  - `limit` (optional): Notes per page (default: 100, max: 200)
  - `properties` (optional): Array of note properties to retrieve
  - `after` (optional): The `after` value from the previous page, to get older notes
- **Outputs:** `notes` with UTC timestamps, `total` (this page), `total_matching` (all pages), `has_more` and `after`

#### Action: `get_deal_notes`
- **Description:** Retrieve a deal's notes, newest first
- **Inputs:**
  - `deal_id` (required): The deal ID to retrieve notes for
  - `limit` (optional): Notes per page (default: 100, max: 200)
  - `properties` (optional): Array of note properties to retrieve
  - `after` (optional): The `after` value from the previous page, to get older notes
- **Outputs:** `notes` with UTC timestamps, `total` (this page), `total_matching` (all pages), `has_more` and `after`

### Communications (LinkedIn Messages)

These actions use HubSpot's [Communications API](https://developers.hubspot.com/docs/api-reference/crm-communications-v3/guide). A logged message appears on the contact's timeline as **LinkedIn message**, the same as **Log activity > LinkedIn message** in the HubSpot UI.

#### Action: `log_linkedin_messages`
- **Description:** Log a LinkedIn message on up to 100 existing contacts in one call, for example everyone who accepted a LinkedIn connection request this week
- **Inputs:**
  - `messages` (required): 1–100 rows. Each row identifies one person by `contact_id`, `email`, or both `first_name` and `last_name` (checked in that order). Optional per row: `message_body`, `timestamp` (Unix milliseconds, or an ISO 8601 date such as `2026-10-21T09:30:00Z` read as UTC when it has no time zone; between 1970 and 9999; defaults to now), `company_id`, `deal_id`
  - `default_message_body` (optional): Text used for rows without their own `message_body`, e.g. "Accepted LinkedIn connection request"
  - `hubspot_owner_id` (optional): Owner shown as the author of every logged message
- **Outputs:**
  - `results`: One row per input with `row_index`, `identifier`, `status`, `contact_id`, `communication_id`, `candidates`, and `error`
  - `logged`, `not_found`, `ambiguous`, `invalid`, `failed`: Counts
  - `unmatched_communication_ids`: IDs of messages HubSpot created without saying which row each belongs to (those rows have `communication_id` null). Usually empty; use these IDs with the get/update/delete actions
  - `success`: `true` only when every row was logged
- **Row statuses:**
  - `logged`: The message was created and associated with the contact (and the company/deal, if given)
  - `not_found`: No contact matched the contact ID, email, or name. Nothing is created; run `upsert_contacts` first and pass the returned `contact_id`
  - `ambiguous`: More than one contact matched; the matching IDs are in `candidates`. The action never guesses between people with the same name. Re-run the row with a `contact_id`
  - `invalid`: The row has no identifier, no message body and no `default_message_body`, an unreadable `timestamp`, or a `company_id`/`deal_id` that doesn't exist
  - `failed`: The contact, company, or deal lookup or HubSpot's create call returned an error, shown in `error`. If HubSpot creates only some messages without saying which rows they belong to, the remaining rows are `failed` with a warning to check HubSpot before retrying, so a retry doesn't log duplicates
- **Note:** All email rows are looked up in one contacts batch read, which finds contacts created moments ago. A match on one of a contact's additional emails (`hs_additional_emails`) counts too. Name rows use HubSpot's exact (`EQ`) CRM search, one request per unique name, spaced to stay under HubSpot's limit of 5 searches per second. HubSpot's search index can lag behind newly created contacts, so after `upsert_contacts` pass the returned `contact_id` (or the email) rather than the name. Contact IDs, company IDs, and deal IDs are each checked with one batch read first, because HubSpot rejects the whole create if one linked record is missing; only the affected rows are skipped. All matched rows are created in a single [batch create](https://developers.hubspot.com/docs/api-reference/crm-communications-v3/batch/post-crm-v3-objects-communications-batch-create) call.

#### Action: `get_linkedin_message`
- **Description:** Get a logged LinkedIn message by ID
- **Inputs:**
  - `communication_id` (required): ID of the logged message (`communication_id` from `log_linkedin_messages`)
- **Outputs:** `communication` with channel type, body, timestamp, owner, and associated contacts, companies, and deals

#### Action: `update_linkedin_message`
- **Description:** Update the text, timestamp, or owner of a logged LinkedIn message
- **Inputs:**
  - `communication_id` (required): ID of the logged message
  - `message_body`, `timestamp`, `hubspot_owner_id` (at least one required). `timestamp` takes the same formats as in `log_linkedin_messages`. An empty `message_body` or `hubspot_owner_id` clears that value
- **Outputs:** `communication`, `success`, `message`, `updated_properties`

#### Action: `delete_linkedin_message`
- **Description:** Delete a logged LinkedIn message. HubSpot moves it to the recycling bin, where it can be restored for 90 days
- **Inputs:**
  - `communication_id` (required): ID of the logged message
- **Outputs:** `success`, `message`, `communication_id`

### Calls and Meetings (Transcripts)

#### Action: `get_contact_calls_and_meetings`
- **Description:** Retrieve call and meeting metadata, with optional call transcripts associated with a contact. Google Meet transcripts are stored on call records via HubSpot's Calling Transcripts API — not on meeting records.
- **Inputs:**
  - `contact_id` (required): The internal object ID of the contact
  - `limit` (optional): Maximum number of calls/meetings to retrieve each (default: 50, max: 100)
  - `include_transcripts` (optional): Fetch full transcripts for returned calls (default: false). For one transcript, use `get_call_transcript` instead
- **Outputs:**
  - `calls`: Array of call objects, each containing:
    - `hs_call_title`: Call title
    - `hs_call_duration`: Duration in milliseconds
    - `hs_call_status`: Call status
    - `hs_call_direction`: INBOUND or OUTBOUND
    - `hs_call_has_transcript`: Whether a transcript exists
    - `hs_call_transcription_id`: Transcript ID (may be null due to a known HubSpot bug even when a transcript exists)
    - `hs_timestamp`: Call time (UTC)
    - `transcript`: Present only when `include_transcripts` is true; array of utterances from the Calling Transcripts API, each with `speakerId`, `text`, and `timestamp`
    - `transcript_error`: Why the transcript couldn't be read, when HubSpot has one that failed to load (e.g. rate limiting). Transcripts are fetched 5 at a time
  - `meetings`: Array of meeting metadata objects (title, start/end time, location — no transcript content)
  - `total_calls`: Number of calls returned
  - `total_meetings`: Number of meetings returned
- **Note:** Requires Sales Hub or Service Hub Professional/Enterprise for Google Meet transcript sync (Conversational Intelligence feature)
- **Transcript fallback:** With `include_transcripts: true`, when `hs_call_transcription_id` is null but `hs_call_has_transcript` is true (known HubSpot bug), the integration automatically falls back to using the call's own ID as the transcript ID to attempt recovery. If nothing is found under that ID, the call has no `transcript` and no `transcript_error`

#### Action: `get_deal_calls_and_meetings`
- **Description:** Retrieve call and meeting metadata, with optional call transcripts associated with a deal. Same transcript behaviour as `get_contact_calls_and_meetings`.
- **Inputs:**
  - `deal_id` (required): The internal object ID of the deal
  - `limit` (optional): Maximum number of calls/meetings to retrieve each (default: 50, max: 100)
  - `include_transcripts` (optional): Fetch full transcripts for returned calls (default: false). For one transcript, use `get_call_transcript` instead
- **Outputs:**
  - `calls`: Array of call objects with transcript utterances (same structure as `get_contact_calls_and_meetings`)
  - `meetings`: Array of meeting metadata objects
  - `total_calls`: Number of calls returned
  - `total_meetings`: Number of meetings returned

#### Action: `get_call_transcript`
- **Description:** Retrieve structured transcript utterances (with speaker IDs and timestamps) for a specific HubSpot call. Use this when you need the full speaker/timestamp breakdown of a transcript rather than the plain-text `hs_call_body` property. Calls the HubSpot Calling Transcripts API directly.
- **Inputs:**
  - `transcript_id` (required): The transcript ID — use `hs_call_transcription_id` from the call record, or the call record ID itself as a fallback when `hs_call_has_transcript` is true but `hs_call_transcription_id` is null (known HubSpot bug)
- **Outputs:**
  - `transcript_id`: The transcript ID queried
  - `utterances`: Array of utterance objects, each with:
    - `speaker`: Object with `id`, `name`, and `email` of the speaker
    - `text`: Spoken text
    - `startTimeMillis`: Start time in milliseconds from start of call
    - `endTimeMillis`: End time in milliseconds from start of call
    - `languageCode`: Language code (e.g. `en-US`)
  - `total_utterances`: Number of utterances returned
- **Note:** Requires `crm.extensions_calling_transcripts.read` scope (already included). Requires Sales Hub or Service Hub Professional/Enterprise for Google Meet transcript sync.
- **When to use vs `get_contact_calls_and_meetings`:** The contact/deal call actions already inline transcripts — use `get_call_transcript` when you have a specific `transcript_id` and want utterances without fetching the entire call list.

### Company Management

#### Action: `get_company`
- **Description:** Retrieve a specific company by its ID with comprehensive properties
- **Inputs:**
  - `company_id` (required): Internal object ID of the company
- **Outputs:** Complete company record with all standard and custom properties

#### Action: `create_company`
- **Description:** Creates a new company in HubSpot CRM
- **Inputs:**
  - `properties` (required): Company properties object containing:
    - `name`: Company name (recommended)
    - `domain`: Company website domain
    - `phone`: Phone number
    - `city`, `state`, `country`: Location information
    - `industry`: Industry classification
    - `numberofemployees`: Number of employees
    - `annualrevenue`: Annual revenue
- **Outputs:** Created company object with `id` and company details

#### Action: `update_company`
- **Description:** Updates an existing company's information
- **Inputs:**
  - `company_id` (required): Company ID to update
  - `properties` (required): Company properties to update
- **Outputs:** Updated company object

#### Action: `search_companies`
- **Description:** Search companies using text queries
- **Inputs:**
  - `query` (required): Search query string
  - `limit` (optional): Results per page (default: 100, max: 200)
  - `after` (optional): `paging.next.after` from the previous call, to get the next page
- **Outputs:** `results`, `total` (all pages) and `paging`

#### Action: `search_companies_by_owner_name`
- **Description:** Search companies assigned to an owner. Use a known owner ID for a single search request, or an exact email for a filtered owner lookup. Name-only lookup reads up to 2,000 owners.
- **Inputs:**
  - `owner_id` (optional): Owner ID; skips owner lookup and takes precedence over email/name. Reuse the returned `owner.id` on subsequent pages
  - `owner_email` (optional): Exact owner email; takes precedence over name
  - `owner_name` (optional): HubSpot owner name to match case-insensitively. A full name match wins; otherwise a first or last name must match exactly one owner, and a name shared by several owners is an error listing them
  - `limit` (optional): Maximum results for this page (default: 100, max: 100)
  - `after` (optional): Cursor from `paging.next.after` to retrieve the next page
  - `properties` (optional): Company properties to return
- **Note:** One of `owner_id`, `owner_email`, or `owner_name` is required. When an ID is supplied, only the owner ID is returned; name/email fields are null to avoid another lookup
- **Outputs:** Matched owner, companies for the requested page, `total`/`page_total` for the current page count, `has_more`, and `paging.next.after` when more owner-matched companies are available

#### Action: `get_company_properties`
- **Description:** Retrieve all available company properties (including custom) from HubSpot with detailed metadata
- **Inputs:**
  - `include_details` (optional): Include full property details (label, type, fieldType, options) instead of just names (default: false)
- **Outputs:**
  - `properties`: Array of company properties (names or detailed objects)
  - `total_properties`: Total count
  - `custom_properties_count`: Number of custom properties
- **Use Case:** Discover what custom properties exist before requesting them

#### Action: `get_deal_properties`
- **Description:** Retrieve all available deal properties (including custom) from HubSpot with detailed metadata
- **Inputs:**
  - `include_details` (optional): Include full property details (default: false)
- **Outputs:** Same as get_company_properties
- **Use Case:** Discover custom deal properties like "Custom Property Example" to use in other actions

#### Action: `get_contact_properties`
- **Description:** Retrieve all available contact properties (including custom) from HubSpot with detailed metadata
- **Inputs:**
  - `include_details` (optional): Include full property details (default: false)
- **Outputs:** Same as get_company_properties
- **Use Case:** Discover custom contact properties for retrieval

### Deal Management

#### Action: `get_deal`
- **Description:** Retrieve a specific deal by its ID with comprehensive properties and timezone conversion
- **Inputs:**
  - `deal_id` (required): Internal object ID of the deal
- **Outputs:** Complete deal record with UTC formatted dates and last contacted information

#### Action: `get_deals`
- **Description:** Retrieve deals with comprehensive pagination support and optional rate limiting - ideal for accessing ALL deals from a pipeline
- **Inputs:**
  - `limit` (optional): Deals per page (default: 50, max: 100)
  - `after` (optional): Pagination cursor to continue from (`pagination.last_after_token` of the previous call)
  - `sort_property` (optional): Property to sort by (default: hs_lastmodifieddate)
  - `sort_direction` (optional): Sort direction ASC/DESC (default: DESC)
  - `fetch_all` (optional): Keep paging until the last page or `max_total` deals (default: false)
  - `pipeline_id` (optional): Filter by specific pipeline ID
  - `year` (optional): Filter by close date year for performance
  - `start_date` / `end_date` (optional): Only deals whose `date_field` falls in this range (UTC dates, e.g. `2026-01-31`). A date that can't be read is an error rather than being ignored
  - `date_field` (optional): `hs_lastmodifieddate` (default), `createdate` or `closedate`
  - `max_total` (optional): Maximum total deals across all pages (default: `limit`, or 100 with `fetch_all`; max: 5000)
  - `delay_between_requests` (optional): Delay in seconds between requests for rate limiting (default: 0, no delay)
- **Outputs:** Array of deals with pagination metadata and UTC formatted dates. `pagination.has_more_pages` is `true` (and `fetched_all_available` `false`) whenever HubSpot has more deals, including when `max_total` stopped the fetch; continue with `pagination.last_after_token`

#### Action: `search_deals`
- **Description:** Search deals with server-side filters and selected properties. Close-date ranges are sent to HubSpot rather than filtered after downloading rows
- **Inputs:**
  - `query` (optional): Text search across deal names
  - `pipeline_id` (optional): Filter by pipeline
  - `deal_stage` (optional): Filter by specific deal stage
  - `year` (optional): Filter by close date year
  - `close_date_start/close_date_end` (optional): Date range filtering with flexible format support
  - `min_amount/max_amount` (optional): Amount range filtering
  - `sort_property` (optional): Sorting options
  - `limit` (optional): Results per page (default: 50, max: 100)
  - `after` (optional): Pagination cursor to continue from (`pagination.after` of the previous call)
  - `fetch_all` (optional): Keep fetching pages until `max_total` deals are found (default: false)
  - `max_total` (optional): Maximum deals across pages when `fetch_all` is true (default: 100); otherwise exactly one page is read
- **Outputs:** Filtered deals with UTC dates, `total_matching` from HubSpot (use `limit: 1` for a count), plus `pagination` (`has_more_pages`, `current_page_size`, `after`)
- **Note:** All filters must match (AND). Close-date bounds are inclusive UTC instants; a date-only end is midnight at the start of that date. A supplied year is intersected with the date range

#### Action: `create_deal`
- **Description:** Creates a new deal with optional associations
- **Inputs:**
  - `properties` (required): Deal properties including dealname, amount, closedate, dealstage, pipeline
  - `associations` (optional): Array of associations to contacts/companies
- **Outputs:** Created deal object with `id` and deal details

#### Action: `update_deal`
- **Description:** Updates an existing deal's properties
- **Inputs:**
  - `deal_id` (required): Deal ID to update
  - `properties` (required): Deal properties to update
- **Outputs:** Updated deal object

#### Action: `get_recent_deals`
- **Description:** Retrieve recently created or modified deals
- **Inputs:**
  - `limit` (optional): Number of deals (default: 100)
  - `sort_property` (optional): Sort property (default: createdate)
  - `sort_direction` (optional): Sort direction (default: DESC)
- **Outputs:** Array of recent deals with UTC formatting

#### Action: `get_deal_pipelines`
- **Description:** Retrieve all deal pipelines and their stages
- **Inputs:** None required
- **Outputs:** Array of all pipelines with their stages and metadata

### Associations Management

#### Action: `get_contact_associations`
- **Description:** Retrieve all associated objects for a contact (companies, deals, tickets, tasks, notes, emails, etc.), with each link's association labels
- **Inputs:**
  - `contact_id` (required): Internal object ID of the contact
  - `association_types` (optional): Array of association types to retrieve - ["companies", "deals", "tickets", "tasks", "notes", "emails", "meetings", "calls"] (default: ["companies", "deals", "meetings"])
  - `limit` (optional): Maximum associations per type (default: 100, max: 500). Pages are followed until the limit is reached
- **Outputs:** Object containing:
  - `contact_id`: The contact ID queried
  - `associations`: Object with arrays for each association type (e.g., companies, deals). Each entry has `toObjectId` and `associationTypes` (`category`, `typeId`, `label`)
  - `total_associations`: Total count across all types
  - `summary`: Count breakdown by type (e.g., companies_count, deals_count)
  - `has_more`: Per type, `true` when the contact has more links than `limit` returned
  - `errors` (only when a type couldn't be read): Per type, HubSpot's error. Those types are left out of `associations` rather than shown as empty; the action fails if every type fails
- **Use Case:** Get everything connected to a contact - "Show me all companies, deals, and tickets for this contact"

#### Action: `get_company_associations`
- **Description:** Retrieve all associated objects for a company (contacts, deals, tickets, etc.), with each link's association labels
- **Inputs:**
  - `company_id` (required): Internal object ID of the company
  - `association_types` (optional): Array of association types - ["contacts", "deals", "tickets", "tasks", "notes", "emails"] (default: ["contacts", "deals", "tickets"])
  - `limit` (optional): Maximum associations per type (default: 100, max: 500)
- **Outputs:** Similar structure to get_contact_associations with company_id
- **Use Case:** Get all contacts and deals associated with a company

#### Action: `get_deal_associations`
- **Description:** Retrieve all associated objects for a deal (contacts, companies, tickets, line items, quotes), with each link's association labels
- **Inputs:**
  - `deal_id` (required): Internal object ID of the deal
  - `association_types` (optional): Array of association types - ["contacts", "companies", "tickets", "line_items", "quotes"] (default: ["contacts", "companies"])
  - `limit` (optional): Maximum associations per type (default: 100, max: 500)
- **Outputs:** Similar structure to get_contact_associations with deal_id
- **Use Case:** Get all contacts and companies involved in a deal

#### Action: `get_association_labels`
- **Description:** List the association types that can link two kinds of record, including custom labels such as "Architect" or "Decision maker"
- **Inputs:**
  - `from_object_type` (required): Type of the first record, e.g. `deals`
  - `to_object_type` (required): Type of the linked record, e.g. `contacts`
- **Outputs:** `labels` (each with `category`, `typeId` and `label`; the default type's label is `null`) and `total`
- **Use Case:** Find the label to pass to `create_association`, or what a `typeId` returned by the `get_*_associations` actions means

#### Action: `create_association`
- **Description:** Link two records, such as a contact to a company or a contact to a deal. Uses HubSpot's default association type unless a label or type ID is given
- **Inputs:**
  - `from_object_type` (required): `contacts`, `companies`, `deals`, or `tickets`
  - `from_object_id` (required): ID of the first record
  - `to_object_type` (required): `contacts`, `companies`, `deals`, or `tickets`
  - `to_object_id` (required): ID of the record to link to
  - `label` (optional): Association label to apply, e.g. `Architect`, matched case-insensitively. An unknown label fails and lists the labels that exist
  - `association_type_id` (optional): Association type ID from `get_association_labels`. Takes precedence over `label`
- **Outputs:** `success`, `message`, and HubSpot's association `response`

### Owners

#### Action: `get_owner`
- **Description:** Retrieve a HubSpot owner by ID
- **Inputs:**
  - `owner_id` (required): The ID of the owner
- **Outputs:** `owner` with name, email, and team information

#### Action: `search_owners`
- **Description:** Find owners (the users who can own records) by email or name, or list them all
- **Inputs:**
  - `email` (optional): Owner's exact email address
  - `name` (optional): Text the owner's full name contains, case-insensitive (e.g. `john` matches John Smith and Ana Johnson)
- **Outputs:** `owners` (`id`, `email`, `firstName`, `lastName`, `userId`, `teams`), `total`, and `complete` (`false` when the portal has more than 2,000 owners and only the first 2,000 were searched)
- **Use Case:** Turn a person's name or email into the owner ID that `hubspot_owner_id` filters use

### Any Object Type

These actions work across HubSpot object types, so questions that the fixed filters of other actions can't answer don't need a new action.

#### Action: `search_crm_objects`
- **Description:** Search any object type with HubSpot's CRM search: filters, a text query, one sort and paging
- **Inputs:**
  - `object_type` (required): `contacts`, `companies`, `deals`, `tickets`, `tasks`, `notes`, `calls`, `emails` or `meetings`. Also accepts `line_items`, `quotes`, `products` and custom object IDs (`2-xxxx`) when the connection has the corresponding optional scopes. Discover custom IDs with `get_object_schemas`
  - `filters` (optional): Filters a record must all match (AND), each `{propertyName, operator, value}`. `values` is used for `IN`/`NOT_IN`, and `highValue` with `value` for `BETWEEN`. Operators: `EQ`, `NEQ`, `LT`, `LTE`, `GT`, `GTE`, `BETWEEN`, `IN`, `NOT_IN`, `HAS_PROPERTY`, `NOT_HAS_PROPERTY`, `CONTAINS_TOKEN`, `NOT_CONTAINS_TOKEN`
  - `filter_groups` (optional): Instead of `filters`, groups of filters that are ORed: `[{"filters": [...]}, ...]`. HubSpot allows 5 groups, 6 filters per group and 18 filters in total
  - `associated_with` (optional): `{object_type, id}`. Only records linked to that contact, company, deal or ticket, e.g. emails on a deal
  - `query` (optional): Text to search for in the object type's default text properties
  - `properties` (optional): Properties to return (defaults to HubSpot's standard set)
  - `sort_property` / `sort_direction` (optional): One property to sort by, `ASCENDING` (default) or `DESCENDING`
  - `limit` (optional): Records per page (default 100, max 200)
  - `after` (optional): The `after` value from the previous page
  - `include_urls` (optional): Make sure each record has its HubSpot page link as `url` (contacts, companies, deals and tickets). HubSpot usually returns `url` itself; when it doesn't, the link is built from the account details, which costs one extra request
- **Outputs:** `results`, `count` (this page), `total` (all pages), `has_more` and `after`
- **Notes:**
  - Dates in filters are Unix milliseconds, e.g. `1793098800000`
  - Dropdown (enumeration) values are the internal values `get_object_properties` lists, and are case-sensitive
  - HubSpot returns at most 10,000 results for one search, and newly changed records can take a few seconds to appear
  - Searching for records linked to a custom object isn't supported by HubSpot's search

#### Action: `get_crm_objects`
- **Description:** Read up to 100 records of any object type by ID, or by a unique property such as `email`
- **Inputs:**
  - `object_type` (required): Object type, as for `search_crm_objects`
  - `ids` (required): Record IDs, or values of `id_property` (1-100)
  - `id_property` (optional): Unique property the `ids` are values of, e.g. `email` for contacts
  - `properties` (optional): Properties to return (defaults to HubSpot's standard set)
  - `associations` (optional): Linked record types to include for each record, e.g. `["contacts", "companies"]`. Up to 100 per type per record; `associations_with_more` lists types that had more
  - `include_urls` (optional): Make sure each record has its HubSpot page link as `url`, as for `search_crm_objects`
- **Outputs:** `results`, `total`, `not_found` (requested IDs that matched nothing) and, when HubSpot reports other problems, `errors`

#### Action: `get_object_properties`
- **Description:** List the properties of any object type, including custom ones, to find the internal names and dropdown values to filter, sort or update by
- **Inputs:**
  - `object_type` (required): Object type, as for `search_crm_objects`
  - `query` (optional): Only properties whose internal name or label contains this text, e.g. `architect`
  - `include_details` (optional): Add `fieldType`, `groupName`, `description`, `hubspotDefined` and dropdown `options` (`label` and `value`)
- **Outputs:** `properties` (`name`, `label`, `type`, plus details) and `total`

#### Action: `get_account_details`
- **Description:** Get the connected account's ID (`portalId`), time zone, UTC offset, currency and app domain
- **Inputs:** None
- **Outputs:** `account`
- **Use Case:** Work out "today" in the account's time zone before filtering by date

### Lists/Segments Management

#### Action: `get_lists`
- **Description:** Retrieve all available lists/segments from HubSpot with filtering options
- **Inputs:**
  - `list_ids` (optional): Array of specific list IDs to retrieve
  - `processing_types` (optional): Filter by list types - ["MANUAL", "DYNAMIC", "SNAPSHOT"]
- **Outputs:** Array of list objects with metadata including size, processing type, and creation dates. Filter definitions aren't included; use `get_list` with `include_filters` for a list's filters

#### Action: `get_list`
- **Description:** Retrieve detailed information about a specific list by ID
- **Inputs:**
  - `list_id` (required): The ILS list ID to retrieve
  - `include_filters` (optional): Include filter branch definitions (default: true)
- **Outputs:** Complete list object with metadata and optional filter definitions

#### Action: `search_lists`
- **Description:** Search for lists by name and other criteria with pagination
- **Inputs:**
  - `query` (optional): Search query for list names
  - `count` (optional): Number of results to return (default: 20, max: 500)
  - `offset` (optional): Pagination offset (default: 0); pass the previous call's `next_offset`
  - `processing_types` (optional): Filter by processing types
- **Outputs:** `results`, `total` (this page), `total_matching` (all pages), `has_more`, and `next_offset` for the next page

#### Action: `get_list_members`
- **Description:** Retrieve list members with optional contact details. Use `get_list` for list size alone
- **Inputs:**
  - `list_id` (required): The ILS list ID to get members from
  - `limit` (optional): Maximum members in this call (default: 50, max: 10000). Large explicit limits read multiple pages
  - `after` (optional): Continuation cursor from the previous response
  - `include_contact_details` (optional): Include contact properties (default: true). Set false for IDs and timestamps only, avoiding batch contact reads
  - `contact_properties` (optional): Contact properties to include (default: ["email", "firstname", "lastname", "phone", "company", "jobtitle"])
  - `include_membership_timestamps` (optional): Include when contacts were added to list (default: true)
- **Outputs:** `after` and `has_more` for continuation, list metadata, array of members with optional contact details, performance statistics, and pagination info. When HubSpot can't return some members' contact details, their IDs are listed in `failed_contact_ids` with the reasons in `errors`, rather than being left out silently

#### Action: `get_list_memberships`
- **Description:** Get raw list member IDs and timestamps without contact details (for advanced use cases)
- **Inputs:**
  - `list_id` (required): The ILS list ID
  - `limit` (optional): Maximum number of memberships to return (default: 1000, max: 10000)
  - `batch_size` (optional): Records per API request (default: 250, max: 250)
- **Outputs:** Array of membership records with contact IDs and timestamps only

### Task Management

#### Action: `create_task`
- **Description:** Create a new HubSpot task and optionally associate it with contacts, companies, or deals
- **Inputs:**
  - `hs_timestamp` (required): Task due date; Unix timestamp in milliseconds or UTC string (HubSpot `hs_timestamp`)
  - `hs_task_body` (optional): The task notes (HubSpot property `hs_task_body`)
  - `hs_task_subject` (optional): Task title
  - `hs_task_status` (optional): Task status (e.g., `COMPLETED`, `NOT_STARTED`)
  - `hs_task_priority` (optional): Task priority (e.g., `LOW`, `MEDIUM`, `HIGH`)
  - `hs_task_type` (optional): Task type (e.g., `EMAIL`, `CALL`, `TODO`)
  - `hubspot_owner_id` (optional): HubSpot owner ID for the assignee
  - `hs_task_reminders` (optional): Reminder time as Unix timestamp in milliseconds
  - `associations` (optional): HubSpot associations array (native `to` / `types` format)
  - `contact_id` (optional): Contact ID to associate the task with
  - `company_id` (optional): Company ID to associate the task with
  - `deal_id` (optional): Deal ID to associate the task with
- **Outputs:**
  - `task`: Created task object
  - `success`: Boolean indicating creation status
  - `message`: Success or error message

#### Action: `get_task`
- **Description:** Retrieve a single task by ID
- **Inputs:**
  - `hs_object_id` (required): HubSpot internal ID of the task record
  - `hs_task_properties` (optional): Array of HubSpot task CRM property internal names to retrieve (e.g. `hs_task_body`, `hubspot_owner_id`, `hs_timestamp`; defaults match create/update task fields)
- **Outputs:**
  - `task`: Task object with requested properties
  - `success`: Boolean indicating retrieval status
  - `message`: Success or error message

#### Action: `list_tasks`
- **Description:** Retrieve tasks. With no filters it lists every task in ID order. With any filter it uses HubSpot's [CRM search API](https://developers.hubspot.com/docs/api-reference/search/guide) and sorts by due date, so you can fetch, for example, one person's open tasks that are overdue or due today.
- **Inputs:**
  - `limit` (optional): Maximum tasks per page (default: 100). Up to 200 when any filter is given; without filters HubSpot returns at most 100
  - `after` (optional): Paging cursor (`paging.next.after`) from the previous call with the same filters
  - `include_associations` (optional): Include linked contact/company/deal IDs (default: false)
  - `hs_task_properties` (optional): Array of HubSpot task CRM property internal names to retrieve (defaults match create/update task fields)
  - `owner_id` (optional): Only tasks assigned to this owner ID
  - `owner_email` (optional): Only tasks assigned to the HubSpot user with this email; resolved with the Owners API. Ignored when `owner_id` is given
  - `status` (optional): Array of statuses to include: `NOT_STARTED`, `IN_PROGRESS`, `WAITING`, `COMPLETED`, `DEFERRED`
  - `exclude_completed` (optional): `true` to leave out completed tasks
  - `priority` (optional): Array of priorities to include: `NONE`, `LOW`, `MEDIUM`, `HIGH`
  - `task_type` (optional): Array of task types to include, e.g. `CALL`, `EMAIL`, `TODO`
  - `due_after` (optional): Only tasks due at or after this time
  - `due_before` (optional): Only tasks due before this time (exclusive)
  - `query` (optional): Text to search for in the task title and notes
  - `contact_id` / `company_id` / `deal_id` (optional): Only tasks associated with this record
  - `sort_direction` (optional): `ASCENDING` (default, oldest due date first) or `DESCENDING`
- **Outputs:**
  - `tasks`: Array of task objects. With `include_associations: true`, includes `associations.contacts`, `associations.companies` and `associations.deals` listing linked record IDs (types with no linked records are omitted)
  - `total`: Number of tasks returned in this response
  - `total_matching`: Number of tasks matching the filters across all pages (filtered searches only)
  - `paging`: Next-page metadata if available
  - `success`: Boolean indicating retrieval status
  - `message`: Success or error message
- **Notes:**
  - `due_after` and `due_before` take Unix milliseconds or an ISO 8601 date. Include the user's UTC offset to filter by their local day: `due_before: "2026-10-28T00:00:00+13:00"` returns everything overdue or due by the end of 27 October in New Zealand. A date without a time zone is read as UTC.
  - HubSpot allows up to 6 filters per search; the owner, each of `status`/`exclude_completed`/`priority`/`task_type`, each due date bound and each linked record count as one.
  - Search results can lag a few seconds behind recent changes, and HubSpot returns at most 10,000 matches per search.
  - Filtered searches make no association requests by default. Enabling `include_associations` makes at least 3 extra requests per page.

#### Action: `update_task`
- **Description:** Update an existing task's content or properties
- **Inputs:**
  - `hs_object_id` (required): HubSpot internal ID of the task record
  - `hs_task_body` (optional): Updated task notes
  - `hs_task_subject` (optional): Updated task title
  - `hs_task_status` (optional): Updated task status
  - `hs_task_priority` (optional): Updated task priority
  - `hs_task_type` (optional): Updated task type
  - `hubspot_owner_id` (optional): Updated HubSpot owner ID
  - `hs_task_reminders` (optional): Updated reminder time in milliseconds
  - `hs_timestamp` (optional): Updated due date (milliseconds or UTC string)
  - `additional_properties` (optional): Additional task properties to update
- **Outputs:**
  - `task`: Updated task object
  - `success`: Boolean indicating update status
  - `updated_properties`: Properties that were modified
  - `message`: Success or error message

#### Action: `delete_task`
- **Description:** Permanently delete a task by ID
- **Inputs:**
  - `hs_object_id` (required): HubSpot internal ID of the task record to delete
- **Outputs:**
  - `success`: Boolean indicating deletion status
  - `hs_object_id`: HubSpot task record ID that was deleted
  - `message`: Success or error message

### Connected user and custom object discovery

#### Action: `get_current_user`
- **Inputs:** none.
- **Outputs:** `email`, `owner` (or null when there is no active owner), and `portal_id`.
- Identifies the user who authorized the shared connection, which may differ from the person chatting. Uses Autohive connection metadata (`connected_user`, `hub_id`); it never puts a token in a URL. Older connections without identity metadata must reconnect, or use `search_owners` with an explicit email.

#### Action: `get_object_schemas`
- **Inputs:** none.
- **Outputs:** `schemas`, including each custom object's `objectTypeId` and property definitions.
- Requires Enterprise and the `crm.schemas.custom.read` grant. Use these IDs in `search_crm_objects`, `get_crm_objects`, `get_object_properties`, `get_association_labels`, `create_association`, and association read actions.
- HubSpot cannot search associations to custom objects with an `associations.*` filter. Read linked IDs with `get_crm_objects` and its `associations` input, then batch-read those records.

### Ticket Management

#### Action: `create_ticket`
- **Inputs:** `subject`, `hs_pipeline_stage` (required internal stage ID), `hs_pipeline` (optional internal pipeline ID), `properties` (optional additional string-valued properties, such as `content`, `hs_ticket_priority`, or `hubspot_owner_id`).
- **Outputs:** `ticket`, the created HubSpot record.
- Uses the default pipeline when no pipeline is specified. Discover stage and pipeline IDs with `get_object_properties` for `tickets` and `include_details: true`. Creation disables transport retries because a timeout can occur after HubSpot has created the record; check HubSpot before retrying an unknown outcome.

#### Action: `update_ticket`
- **Inputs:** `ticket_id` and a nonempty `properties` map of internal names to string values.
- **Outputs:** `ticket`, the updated record. Only supplied properties change; an empty string clears a value.

#### Action: `search_conversations`
- **Inputs:** optional `inbox_id`, `contact_id`, `ticket_id`, `status` (`OPEN` or `CLOSED`), `archived`, `limit` (1–500, default 100), and `after`.
- **Outputs:** `results`, `paging`, `has_more`, and `after`. Pass the returned cursor to retrieve the next page. Threads are ordered by ascending ID.
- Uses HubSpot's native thread filters; this is not full-text message search. Requires `conversations.read`.

#### Action: `get_recent_tickets`
- **Description:** Retrieve a single page of recent support tickets with filtering and sorting capabilities. By default, tickets are sorted by their most recent modification, not their creation date.
- **Inputs:**
  - `limit` (optional): Number of tickets to retrieve (default: 20, max: 100)
  - `status` (optional): Filter by the internal stage ID from your HubSpot ticket pipeline; stage IDs are account-specific
  - `sort_property` (optional): Property to sort by (default: hs_lastmodifieddate)
  - `sort_direction` (optional): Sort direction ASC/DESC (default: DESC)
- **Outputs:** A `tickets` response object containing `results`, `total`, and optional `paging`, with subject, content, priority, status, and assigned owner ID information. Ticket properties are optional and may be `null` when unset. The integration preserves missing, empty, and null values without inventing subjects or dropping tickets.
- **API:** [Ticket property behavior](https://developers.hubspot.com/docs/api-reference/legacy/crm/objects/tickets/guide#retrieve-tickets) and [CRM search](https://developers.hubspot.com/docs/api-reference/legacy/crm/search-the-crm)

#### Action: `get_ticket_conversation`
- **Description:** Retrieve the complete conversation thread associated with a support ticket
- **Inputs:**
  - `ticket_id` (required): ID of the ticket to retrieve conversation for
- **Outputs:** Sorted conversation messages with sender information, timestamps, and message types. Reads up to 20 pages of messages; a longer conversation says so in `conversation.message`. Fails if HubSpot can't return the messages, rather than showing an empty conversation

#### Action: `add_ticket_comment`
- **Description:** Add an internal CRM note to an existing ticket
- **Inputs:**
  - `ticket_id` (required): Ticket ID to add the note to
  - `comment` (required): Note text to add
- **Outputs:** Operation result with success status, created note details, and the association verification response
- **Verification:** The action verifies the created note is discoverable through the ticket association before returning success. If HubSpot creates the note but the ticket association cannot be verified, the action deletes the note and returns an error so workflows do not receive a false-positive success.
- **Note:** HubSpot Help Desk internal comments are represented through CRM notes for this action. This does not use the deprecated Conversations thread comment write path.

### Marketing Emails

#### Action: `get_marketing_emails`
- **Description:** Retrieve a list of marketing emails with optional filtering by archived and published status
- **Inputs:**
  - `limit` (optional): Maximum number of emails to return (default: 50, max: 100)
  - `after` (optional): Pagination cursor for fetching next page of results
  - `archived` (optional): Filter by archived status (default: false)
  - `is_published` (optional): `true` for only published emails, `false` for only unpublished; omit for both
- **Outputs:**
  - `emails`: Array of marketing email objects with id, name, subject, type, state, created_at, updated_at
  - `total`: Total number of emails returned
  - `paging`: Pagination information for fetching additional results

### Campaigns

#### Action: `get_campaigns`
- **Description:** Retrieve a list of marketing campaigns with optional filtering by name. Uses HubSpot v3 Campaigns API.
- **Inputs:**
  - `limit` (optional): Maximum number of campaigns to return (default: 50, max: 100)
  - `after` (optional): Pagination cursor for fetching next page of results
  - `name` (optional): Filter campaigns by name (substring matching)
  - `sort` (optional): Field to sort by: hs_name, createdAt, updatedAt (prefix with - for descending). Default: -updatedAt
- **Outputs:**
  - `campaigns`: Array of campaign objects with id, name, start_date, end_date, status, notes, owner, created_at, updated_at
  - `total`: Total number of campaigns
  - `paging`: Pagination information

#### Action: `get_campaign`
- **Description:** Retrieve a specific marketing campaign by ID with full details including associated assets. Optionally provide date range to include asset metrics.
- **Inputs:**
  - `campaign_id` (required): The GUID of the campaign to retrieve
  - `start_date` (optional): Start date for metrics period (YYYY-MM-DD format)
  - `end_date` (optional): End date for metrics period (YYYY-MM-DD format)
- **Outputs:**
  - `campaign`: Campaign object with id, name, start_date, end_date, status, notes, owner, audience, currency_code, utm, color_hex, budget_total, spend_total, created_at, updated_at, assets

#### Action: `get_campaign_assets`
- **Description:** Retrieve specific asset types (landing pages, emails, forms, etc.) for a campaign with performance metrics.
- **Inputs:**
  - `campaign_id` (required): The GUID of the campaign
  - `asset_type` (required): Type of assets to retrieve (LANDING_PAGE, MARKETING_EMAIL, FORM, BLOG_POST, SOCIAL_POST, CTA, WORKFLOW, SMS)
  - `start_date` (optional): Start date for metrics period (YYYY-MM-DD format)
  - `end_date` (optional): End date for metrics period (YYYY-MM-DD format). HubSpot only returns metrics when both dates are given
  - `limit` (optional): Maximum number of assets to return (default: 50, max: 100)
  - `after` (optional): Pagination cursor
- **Outputs:**
  - `campaign_id`: The campaign GUID
  - `asset_type`: The type of assets returned
  - `assets`: Array of assets with id, name, and metrics (VIEWS, SUBMISSIONS, CLICKS, SENT, OPEN, etc.)
  - `total`: Total number of assets returned
  - `paging`: Pagination information

#### Action: `get_campaign_performance`
- **Description:** Retrieve comprehensive campaign performance metrics across all asset types (landing pages, emails, forms, blog posts). Returns aggregated totals for views, submissions, contacts, email opens/clicks, etc.
- **Inputs:**
  - `campaign_id` (required): The GUID of the campaign
  - `start_date` (optional): Start date for metrics period (YYYY-MM-DD format)
  - `end_date` (optional): End date for metrics period (YYYY-MM-DD format). HubSpot only returns metrics when both dates are given; without them every total is 0
- **Outputs:**
  - `campaign_id`: The campaign GUID
  - `date_range`: Object with start_date and end_date
  - `landing_pages`: Assets array with totals (views, submissions, contacts_first_touch, contacts_last_touch, customers)
  - `marketing_emails`: Assets array with totals (sent, open, clicks)
  - `forms`: Assets array with totals (views, submissions, conversion_rate)
  - `blog_posts`: Assets array with totals (views, submissions, contacts)
  - `summary`: High-level aggregated metrics across all asset types

## Requirements

The integration has the following dependencies:

* `autohive-integrations-sdk` - Core SDK for Autohive integrations

## Usage Examples

**Example 1: Getting a contact by email, then by ID**
```json
{
  "email": "john.smith@company.com",
  "properties": ["firstname", "lastname", "jobtitle", "hubspot_owner_id"]
}
```

```json
{
  "contact_id": "501"
}
```

**Example 2: Creating a new contact**
```json
{
  "properties": {
    "email": "john.smith@company.com",
    "firstname": "John",
    "lastname": "Smith",
    "phone": "+1-555-0123",
    "company": "Acme Corporation",
    "jobtitle": "Sales Manager"
  }
}
```

**Example 3: Creating a new deal with associations**
```json
{
  "properties": {
    "dealname": "Q4 Enterprise Software Deal",
    "amount": "50000",
    "closedate": "2025-12-31",
    "dealstage": "appointmentscheduled",
    "pipeline": "default"
  },
  "associations": [{
    "types": [{
      "associationCategory": "HUBSPOT_DEFINED",
      "associationTypeId": 3
    }],
    "to": {
      "id": "123456789"
    }
  }]
}
```

**Example 4: Searching deals with date range**
```json
{
  "query": "Enterprise",
  "close_date_start": "2025-01-01",
  "close_date_end": "2025-12-31",
  "min_amount": 10000,
  "pipeline_id": "default"
}
```

**Supported Date Formats:**
- `YYYY-MM-DD` (ISO format, recommended): `2025-01-01`
- `DD MMM YYYY H:MM PM`: `22 Aug 2025 3:46 PM`
- `DD MMM YYYY`: `22 Aug 2025`
- `MM/DD/YYYY`: `08/22/2025`
- `DD/MM/YYYY`: `22/08/2025`

**Note:** Relative date formats like "Today at 3:00 PM" are not supported. Use explicit dates to avoid timezone ambiguity.

**Example 5: Getting all deals from a pipeline with pagination**
```json
{
  "pipeline_id": "default",
  "fetch_all": true,
  "max_total": 1000,
  "sort_property": "closedate",
  "sort_direction": "DESC"
}
```

**Example 6: Adding an internal note to a support ticket**
```json
{
  "ticket_id": "123456789",
  "comment": "Following up on the customer's request. The issue has been resolved and we've updated the system accordingly."
}
```

**Example 7: Getting all lists/segments**
```json
{
  "processing_types": ["DYNAMIC", "MANUAL"]
}
```

**Example 8: Getting list members with contact details**
```json
{
  "list_id": "1084",
  "limit": 500,
  "contact_properties": ["email", "firstname", "lastname", "company", "jobtitle"],
  "include_membership_timestamps": true
}
```

**Example 9: Searching for specific lists**
```json
{
  "query": "Customer",
  "count": 50,
  "processing_types": ["DYNAMIC"]
}
```

**Example 10: Get all associations for a contact**
```json
{
  "contact_id": "123456",
  "association_types": ["companies", "deals", "tickets", "tasks"],
  "limit": 200
}
```

**Response:**
```json
{
  "contact_id": "123456",
  "associations": {
    "companies": [
      {
        "toObjectId": 789012,
        "associationTypes": [
          {
            "category": "HUBSPOT_DEFINED",
            "typeId": 1,
            "label": "Primary"
          }
        ]
      }
    ],
    "deals": [
      {
        "toObjectId": 345678,
        "associationTypes": [
          {
            "category": "HUBSPOT_DEFINED",
            "typeId": 4,
            "label": null
          },
          {
            "category": "USER_DEFINED",
            "typeId": 42,
            "label": "Architect"
          }
        ]
      }
    ],
    "tickets": [],
    "tasks": []
  },
  "total_associations": 2,
  "summary": {
    "companies_count": 1,
    "deals_count": 1,
    "tickets_count": 0,
    "tasks_count": 0
  },
  "has_more": {
    "companies": false,
    "deals": false,
    "tickets": false,
    "tasks": false
  }
}
```

**Example 10b: Link a contact to a deal as the deal's architect**
```json
{
  "from_object_type": "deals",
  "from_object_id": "345678",
  "to_object_type": "contacts",
  "to_object_id": "123456",
  "label": "Architect"
}
```

**Example 11: Get all contacts and deals for a company**
```json
{
  "company_id": "789012",
  "association_types": ["contacts", "deals"]
}
```

**Example 12: Get all associated objects for a deal**
```json
{
  "deal_id": "345678",
  "association_types": ["contacts", "companies", "line_items"]
}
```

**Example 13: Discover all deal properties (including custom)**
```json
{
  "include_details": true
}
```

**Response:**
```json
{
  "properties": [
    {
      "name": "dealname",
      "label": "Deal Name",
      "type": "string",
      "fieldType": "text",
      "groupName": "dealinformation",
      "hubspotDefined": true
    },
    {
      "name": "custom_property_example",
      "label": "Custom Property Example",
      "type": "enumeration",
      "fieldType": "select",
      "groupName": "dealinformation",
      "hubspotDefined": false,
      "options": [
        {"label": "German Shepherd", "value": "german_shepherd"}
      ]
    }
  ],
  "total_properties": 45,
  "custom_properties_count": 3
}
```

**Example 14: Get deal with custom properties**
```json
{
  "deal_id": "123456",
  "properties": ["dealname", "amount", "closedate", "custom_property_example", "my_custom_field"]
}
```

**Response includes custom property values:**
```json
{
  "deal": {
    "id": "123456",
    "properties": {
      "dealname": "Q4 Enterprise Deal",
      "amount": "50000",
      "closedate": "31 Dec 2025 11:59 PM UTC",
      "custom_property_example": "german_shepherd",
      "my_custom_field": "Custom value here"
    }
  }
}
```

**Example 15: Get marketing emails**
```json
{
  "limit": 25,
  "archived": false
}
```

**Response:**
```json
{
  "emails": [
    {
      "id": "12345678",
      "name": "Q4 Newsletter",
      "subject": "Your Monthly Update",
      "type": "REGULAR",
      "state": "PUBLISHED",
      "created_at": "2025-10-01T10:00:00Z",
      "updated_at": "2025-10-15T14:30:00Z"
    }
  ],
  "total": 1,
  "paging": {
    "next": {
      "after": "abc123"
    }
  }
}
```

**Example 16: Get marketing email statistics**
```json
{
  "email_id": "12345678"
}
```

**Response:**
```json
{
  "email_id": "12345678",
  "statistics": {
    "sent": 5000,
    "delivered": 4850,
    "open": 1200,
    "click": 350,
    "bounce": 150,
    "unsubscribed": 25,
    "spam_report": 5,
    "open_rate": 0.247,
    "click_rate": 0.072,
    "bounce_rate": 0.03
  }
}
```

**Example 17: Get marketing campaigns**
```json
{
  "limit": 50
}
```

**Response:**
```json
{
  "campaigns": [
    {
      "id": "98765432",
      "name": "Product Launch 2025",
      "app_id": 113,
      "app_name": "MarketingEmail"
    }
  ],
  "total": 1
}
```

**Example 18: Emails on a deal since 1 October 2026, newest first (`search_crm_objects`)**
```json
{
  "object_type": "emails",
  "associated_with": {"object_type": "deals", "id": "345678"},
  "filters": [{"propertyName": "hs_timestamp", "operator": "GTE", "value": 1790812800000}],
  "properties": ["hs_email_subject", "hs_email_direction", "hs_timestamp"],
  "sort_property": "hs_timestamp",
  "sort_direction": "DESCENDING",
  "limit": 50
}
```

**Example 19: Open deals in either of two stages, with page links (`search_crm_objects`)**
```json
{
  "object_type": "deals",
  "filter_groups": [
    {"filters": [{"propertyName": "dealstage", "operator": "EQ", "value": "appointmentscheduled"}]},
    {"filters": [{"propertyName": "dealstage", "operator": "EQ", "value": "qualifiedtobuy"}]}
  ],
  "properties": ["dealname", "amount", "closedate", "hubspot_owner_id"],
  "include_urls": true
}
```

**Example 20: Read contacts by ID with their companies (`get_crm_objects`)**
```json
{
  "object_type": "contacts",
  "ids": ["501", "502"],
  "properties": ["firstname", "lastname", "email", "jobtitle"],
  "associations": ["companies"]
}
```

**Example 21: Get one person's open tasks that are overdue or due today (New Zealand time)**
```json
{
  "owner_email": "rep@example.com",
  "include_associations": true,
  "exclude_completed": true,
  "due_before": "2026-10-28T00:00:00+13:00",
  "hs_task_properties": ["hs_task_subject", "hs_task_body", "hs_task_status", "hs_task_priority", "hs_timestamp"]
}
```

**Response:**
```json
{
  "tasks": [
    {
      "id": "11",
      "properties": {
        "hs_task_subject": "Call Acme about renewal",
        "hs_task_status": "NOT_STARTED",
        "hs_task_priority": "HIGH",
        "hs_timestamp": "24 Oct 2026 08:00 PM UTC"
      },
      "associations": {
        "contacts": {"results": [{"id": "501"}]},
        "deals": {"results": [{"id": "701"}]}
      }
    }
  ],
  "total": 1,
  "total_matching": 1,
  "paging": null,
  "success": true,
  "message": "Tasks retrieved successfully"
}
```

## Common Workflows

### Task Triage Workflow
1. Fetch the user's open tasks due before tomorrow's local midnight with `list_tasks` (`owner_email` or `owner_id`, `exclude_completed: true`, `due_before`, `include_associations: true`)
2. Page with `after` while `paging.next.after` is returned; `total_matching` says how many tasks matched
3. For tasks that need context, read the linked contacts, companies and deals listed in each task's `associations` with `get_crm_objects` (one call per object type)
4. Pull recent activity on a linked record with `search_crm_objects`: `object_type` `notes`, `emails`, `calls` or `meetings`, `associated_with` the record, an `hs_timestamp` `GTE` filter, sorted by `hs_timestamp` `DESCENDING`
5. Use `get_account_details` for the account's time zone when working out "today", and `include_urls` to give the user links to the records

### Ad-hoc Query Workflow
1. Find the object type's property names and dropdown values with `get_object_properties` (`query` narrows them down)
2. Turn people's names or emails into owner IDs with `search_owners`
3. Run the query with `search_crm_objects`, paging with `after` while `has_more` is true
4. Read linked records in bulk with `get_crm_objects` and its `associations` input

### Contact Management Workflow
1. Search for existing contact using `get_contact` by email
2. If contact doesn't exist, create new contact with `create_contact`
3. Update contact information as needed with `update_contact`
4. Add or remove the contact from marketing lists using `add_contact_to_list` or `remove_contact_from_list`
5. Track recent email conversations with `get_contact_emails`

### Note Management Workflow
1. Add notes to contacts after interactions using `create_note`
2. Associate notes with multiple objects (contact, company, deal) for complete context
3. Retrieve all notes for a contact using `get_contact_notes`
4. Update existing notes with new information using `update_note`
5. Delete outdated or incorrect notes using `delete_note`
6. Review notes across companies and deals using `get_company_notes` and `get_deal_notes`

### Sales Pipeline Management
1. Retrieve pipeline structure using `get_deal_pipelines`
2. Create deals using `create_deal` with proper stage and pipeline assignment
3. Search and filter deals using `search_deals` for specific criteria
4. Use `get_deals` with fetch_all for complete pipeline analysis
5. Update deal stages and properties as they progress with `update_deal`
6. For large pipelines, use `get_deals` with `delay_between_requests` to avoid rate limits

### LinkedIn Connection Logging Workflow
1. Add people who aren't in HubSpot yet with `upsert_contacts` (needs an email per person)
2. Log the messages with `log_linkedin_messages`, passing each `contact_id` returned by step 1 and a `default_message_body` such as "Accepted LinkedIn connection request"
3. Re-run any `ambiguous` rows with the right `contact_id` from `candidates`
4. Fix or remove a wrongly logged message with `update_linkedin_message` or `delete_linkedin_message`

### Lists/Segments Management Workflow
1. Discover available lists using `get_lists` with optional filtering by processing types
2. Search for specific lists using `search_lists` with name queries
3. Get detailed list information with `get_list` including filter definitions for dynamic lists
4. Add contacts to manual or snapshot lists using `add_contact_to_list`
5. Remove contacts that are no longer in the source audience using `remove_contact_from_list`
6. Export list members with complete contact details using `get_list_members`
7. For performance-critical operations, use `get_list_memberships` to get raw member IDs first
8. Use pagination with appropriate limits to manage large lists (10K+ members)

### Associations Discovery Workflow
1. Get a contact by email using `get_contact`
2. Use `get_contact_associations` to retrieve all related objects (companies, deals, meetings)
3. For each associated company ID, use `get_company` to fetch company details
4. For each associated deal ID, use `get_deal` to fetch deal details with stage information
5. Cross-reference relationships using `get_company_associations` or `get_deal_associations`
6. Build a complete relationship map of the contact's CRM network

### Custom Properties Workflow
1. Use `get_deal_properties` with `include_details: true` to discover all available deal properties (or `get_object_properties` for any object type)
2. Identify custom properties by checking `hubspotDefined: false`
3. Note the internal property `name` (e.g., "custom_property_example")
4. Use `get_deal` or `get_deals` with the `properties` parameter including your custom property names
5. Custom property values will be included in the response
6. For dropdown/select fields, the response contains the internal value (e.g., "german_shepherd" not "German Shepherd")

### Customer Support Workflow
1. Retrieve recent tickets using `get_recent_tickets` with status filtering
2. Get complete conversation history with `get_ticket_conversation`
3. Add internal ticket notes with `add_ticket_comment`
4. Update ticket properties as issues are resolved

### Company Account Management
1. Search for existing companies using `search_companies`
2. Create new company records with `create_company`
3. Retrieve complete company profiles with `get_company`
4. Update company information with `update_company`
5. Discover available properties with `get_company_properties`

### Marketing Analytics Workflow
1. List all marketing emails using `get_marketing_emails` to see email campaigns
2. Browse marketing campaigns using `get_campaigns` to see all campaign initiatives (filter by name if needed)
3. Get campaign details with `get_campaign` to see associated content and basic info
4. Get comprehensive performance metrics with `get_campaign_performance` for landing page views, email opens/clicks, form submissions
5. Drill down into specific asset types with `get_campaign_assets` (e.g., just landing pages or just emails)

### Advanced Deal Analytics
1. Use `get_deals` with specific pipeline_id for comprehensive pipeline analysis
2. Filter by year or date ranges for performance optimization
3. All dates are provided in UTC format for consistency
4. Implement pagination for large datasets to manage chat context
5. Use rate limiting actions for high-volume data processing

## Testing

All live tests that create, update, link, unlink or delete data are marked
`destructive` and skip unless `--run-hubspot-destructive` is explicitly supplied.
Unmarked live tests reject write requests before opening a network session.
CI/default pytest selects only mocked unit tests; broad live selections remain
read-only unless the destructive opt-in is deliberately enabled.

The read-optimization checks use only existing records and reject writes before
sending requests. Run them separately with:

```bash
pytest hubspot/tests/test_hubspot_integration.py -m "integration and not destructive" -k TestLegacyReadEfficiency -rs
```

Set `HUBSPOT_ACCESS_TOKEN` to a fresh OAuth token in the local environment; do not
commit it. For full coverage, configure `HUBSPOT_TEST_DEAL_ID` to a search-indexed
deal with a close date, `HUBSPOT_TEST_OWNER_ID` to an owner with an email, and
`HUBSPOT_TEST_LIST_ID` to a contact list with at least two readable members.
`HUBSPOT_TEST_CONTACT_ID` and `HUBSPOT_TEST_DEAL_ID` should have a real transcript
ID among their five latest calls to exercise transcript opt-in. Set
`HUBSPOT_TEST_CONVERSATION_TICKET_ID` to a ticket with existing conversation
replies to verify the current ticket lookup and actual message retrieval.
Missing credentials or data fixtures are reported as skips; permission errors
and failed reads fail the tests. Successful request counts exclude rate-limit
retries. These tests do not validate ticket writes or change account data.


To run the tests included with the integration:

1. From the repository root, install the test and integration dependencies
2. Run mocked unit tests with `pytest hubspot/`
3. For live tests, configure the HubSpot variables documented in `.env.example`
4. Run read-only live tests with `pytest hubspot/tests/test_hubspot_integration.py -m "integration and not destructive"`
5. To run only the read-only ticket tests, append `-k TestGetRecentTickets` to the read-only command. These request pages of 5 and 100 tickets, check limits/sorting and response structure, and compare the action output with the raw API response so missing/null values or records cannot silently be dropped. An empty account skips ticket-record coverage rather than claiming it was exercised.
6. Optionally set `HUBSPOT_TEST_UNSET_SUBJECT_TICKET_ID` to a dedicated test ticket within the latest 100 modified tickets whose search response contains an explicit `subject: null`. This enables the targeted live regression; it fails if the configured fixture is absent or no longer null, and skips if the variable is unset. Tests do not create or modify the fixture.
7. To run the destructive ticket-note test, set `HUBSPOT_TEST_TICKET_ID` to a test ticket and run `pytest hubspot/tests/test_hubspot_integration.py -m "integration and destructive" --run-hubspot-destructive -k TestAddTicketComment`. The test creates an internal note, verifies it is associated with the ticket through HubSpot's associations API, then deletes the note.
8. To run the destructive LinkedIn message, contact upsert, and record-linking tests, run `pytest hubspot/tests/test_hubspot_integration.py -m "integration and destructive" --run-hubspot-destructive -k "LinkedInMessageWorkflow or UpsertContacts or CreateAssociation"`:
   - `TestLinkedInMessageWorkflow` logs a LinkedIn message on `HUBSPOT_TEST_CONTACT_ID`, reads it, edits it, checks the edit saved, deletes it, and checks it is gone
   - `TestUpsertContacts` changes the job title of the contact with `HUBSPOT_TEST_CONTACT_EMAIL`, checks it saved on the same contact, then restores the original value
   - `TestCreateAssociation` links `HUBSPOT_TEST_CONTACT_ID` to `HUBSPOT_TEST_COMPANY_ID`, checks the link appears, then removes it. It skips if the two are already linked, so use an unlinked pair

Use a current HubSpot OAuth access token for a dedicated test account, with the `tickets` scope for ticket tests. Missing credentials skip live tests; expired tokens, permission errors, and API failures fail rather than passing. Refresh expired tokens through your HubSpot OAuth app's token-refresh flow and update the local `.env`; never commit tokens.

**Warning: destructive tests mutate real account data.** Run the list-membership tests deliberately on a test account with `pytest hubspot/tests/test_hubspot_integration.py -m "integration and destructive" --run-hubspot-destructive -k contact_to_static_list`.

The destructive tests use these HubSpot test variables, all listed in `.env.example`:

| Variable | Purpose |
| --- | --- |
| `HUBSPOT_ACCESS_TOKEN` | OAuth access token for the live test account |
| `HUBSPOT_TEST_LIST_ID` | ID of a manual or snapshot test list |
| `HUBSPOT_TEST_CONTACT_ID` | Contact used for list-membership, LinkedIn message, and record-linking tests |
| `HUBSPOT_TEST_CONTACT_EMAIL` | Email of an existing test contact, used by the contact upsert test |
| `HUBSPOT_TEST_COMPANY_ID` | Company not yet linked to the test contact, used by the record-linking test |

Both membership tests detect the contact's initial membership and restore that state in cleanup, including when an assertion fails.

The test suite includes:
- Authentication and token management tests
- Contact, company, and deal CRUD operation tests
- Ticket management and conversation threading tests
- Marketing emails and campaigns retrieval tests
- Pagination and rate limiting functionality tests
- Timezone conversion accuracy tests
- Error handling and validation tests

## API Limitations and Best Practices

- HubSpot API has rate limits (100 requests per 10 seconds for most endpoints)
- The integration includes built-in retry/backoff for transient `429` rate-limit responses on high-volume read/search/list paths, including composite calls/meetings actions and transcript fetches
- Large deal retrievals should use `get_deals` with `delay_between_requests` to avoid rate limits
- Date filtering works best with the integration's client-side post-processing
- All dates are returned in UTC format for consistency
- Pagination is essential for pipelines with 100+ deals
- Some properties may be read-only depending on your HubSpot subscription level
- `add_contact_to_list` and `remove_contact_from_list` require `crm.lists.read` and `crm.lists.write`, and only support manual or snapshot lists
- Existing connections must be reauthorized after new OAuth scopes are introduced

## Performance Optimization

- Use `fetch_all: false` (default) for initial exploration to avoid context overflow
- Enable `fetch_all: true` only when you need complete datasets
- Apply `year` or `date_range_months` filters to reduce response sizes
- Use `get_deals` with `delay_between_requests`: 1.0 for pipelines with 2000+ deals
- Implement `max_total` limits to prevent runaway queries
- Leverage pipeline_id filtering for focused analysis

## Support

For issues specific to this integration, check:
1. HubSpot API documentation and status
2. OAuth token validity and refresh requirements
3. Required permissions and scopes are granted
4. Rate limiting and pagination parameters
5. UTC date format consistency

For Autohive platform support, contact your Autohive administrator.


## Gap-analysis follow-ups (3.7.0)

- Label creation reads existing association types, including their pages, and retains the target pair's labels. If the read fails or hits its request cap, it does not write an incomplete replacement.
- Batch reads using `id_property` automatically request that property, preserving the lookup value even when records arrive in a different order.
- List-member exports report missing contacts in partial/207 batch responses as `failed_contact_ids` and `errors`, while retaining successful contacts.
- Ticket conversations retain rich-text-only messages. `message` falls back to HTML when plain text is absent; `rich_text` preserves the original HTML when supplied.
- With `include_details`, `get_object_properties` resolves externally backed deal/ticket pipeline and stage dropdown options through the pipelines API. Stage options include `pipeline_id`.

Unit tests verify these request and response contracts. A live portal must still
confirm the optional scope grants, label updates, association paging and empty
results, email search permission, list offsets, and record links (including EU
portals). Ticket write tests are opt-in and must use a dedicated test portal.


Provider references: [ticket creation and updates](https://developers.hubspot.com/docs/api-reference/latest/crm/objects/tickets/guide),
[custom object schemas](https://developers.hubspot.com/docs/api-reference/latest/crm/objects/schemas/get-schemas),
[pipelines](https://developers.hubspot.com/docs/api-reference/latest/crm/pipelines/get-pipelines),
and [optional OAuth scopes](https://developers.hubspot.com/docs/guides/apps/public-apps/overview#scope-types).

New live-test settings: `HUBSPOT_TEST_CUSTOM_OBJECT_TYPE` enables custom-object
schema/search/read checks. `HUBSPOT_TEST_TICKET_STAGE_ID` and
`HUBSPOT_TEST_TICKET_PIPELINE_ID` enable the opt-in destructive ticket test,
which creates a test ticket, updates it, and archives it in cleanup.

For a full live run on a dedicated test account:

```bash
pytest hubspot/tests/test_hubspot_integration.py -m integration --run-hubspot-destructive
```

This includes the task create/read/update/delete lifecycle. Set
`HUBSPOT_TEST_PRODUCTS_ID`, `HUBSPOT_TEST_LINE_ITEMS_ID`, and
`HUBSPOT_TEST_QUOTES_ID` to existing fixture records to verify real record reads
rather than empty search responses. Keep fixture IDs in the ignored local `.env`
or your CI environment, and keep tokens out of source control. Optional fixture
settings left blank are reported as skipped, not passed.

### Log and update calls and meetings

- **Create Call** (`create_call`) logs a CRM call activity. Supply a title and optionally the call timestamp, notes, duration in milliseconds, owner ID, contact ID, `direction` (`INBOUND` or `OUTBOUND`), `outcome`, or `call_type`. It returns the created call record and does not place a phone call.
- **Update Call** (`update_call`) updates a logged call by `call_id` with any of those fields except `contact_id`. Supply at least one field. Omitted fields remain unchanged; an empty `body` clears notes and `duration_ms: 0` sets zero duration. It returns the updated call record.
- `outcome` is the internal `hs_call_disposition` ID, and `call_type` is the account’s internal `hs_activity_type` option value. Supply internal values rather than display labels; this integration does not automatically look them up. These writes use the existing `crm.objects.contacts.write` scope, with no OAuth scope changes.
- **Update Meeting** takes the HubSpot CRM meeting ID and at least one field to change: title, description, internal notes, location, start time, end time, or outcome. Unspecified fields are preserved. The action updates the CRM activity and returns the updated meeting record. It does not send a calendar invite.

## Fundraising records and webhook reconciliation

The generic read actions already support custom objects: `get_object_schemas`,
`get_object_properties`, `search_crm_objects`, and `get_crm_objects`. Use
`get_association_labels` and `create_association` to link records. A custom
property on a Contact is different from a separate custom object; always use
its actual object type ID.

### Record writes

| Action | Required inputs | Output |
| --- | --- | --- |
| `create_crm_object` | `object_type`, `properties` | `record` with ID and properties |
| `update_crm_object` | `object_type`, `record_id`, `properties` | Updated `record` |
| `upsert_crm_object` | `object_type`, `id_property`, `id_value`, `properties` | Created or updated `record` |

These write actions accept `contacts`, `companies`, `deals`, or custom object IDs
such as `2-123`. Custom object writes require the `crm.objects.custom.write`
scope and a HubSpot account entitled to custom objects. Add this permission to
the HubSpot OAuth app's optional scopes, include it in the platform provider's
requested scopes, deploy the integration, and reauthorise the connection.
Changing `config.json` alone does not update the provider or an existing grant.
The platform's HubSpot authorisation flow sends feature scopes as optional;
accounts that cannot grant a scope can still connect, but cannot use its actions.

Use internal property names and option values. Numbers and booleans are sent in
HubSpot's string format; null or an empty string clears a value. A list of strings
sets multiple checkbox selections, replacing existing selections. To append an
option without removing existing roles, use a leading semicolon string, such as
`;donor`, with the account's actual internal option value. Dates must already be
formatted for HubSpot, for example `2026-11-30` for a date property.

`get_object_properties` and the Contact/Company/Deal property-discovery actions
return `modificationMetadata`, `calculated` and `hasUniqueValue` when supplied by
HubSpot and `include_details` is true. Missing metadata is not a writable guarantee.

### Upsert a gift without a search and create race

Create a custom unique property on the gift object in HubSpot first, such as
`stripe_payment_id`, with `hasUniqueValue=true`. The upsert action verifies that
property before calling HubSpot's native batch upsert endpoint with one record.
It intentionally does not use email; use `upsert_contacts` for email matching.

```json
{
  "object_type": "2-123",
  "id_property": "stripe_payment_id",
  "id_value": "pi_example",
  "properties": {
    "amount_received": 25,
    "receipt_issued": false
  }
}
```

The object ID and property names above are examples, not a customer schema.
Use the same payment key when reconciling repeated events for the same gift.
Multiple event types can describe one payment, so an event ID alone is not a
suitable gift identifier. A subscription ID alone would collapse recurring
instalments into one gift. Unique-key upsert prevents duplicate gift records;
it does not make emails, totals incremented by the agent, or multi-record
workflows exactly once. Set absolute values and retain durable workflow state
outside an integration invocation.

A plain create is not automatically resent after a connection error. An uncertain
create may already have succeeded; reconcile it before trying again. Upsert
responses that are pending, canceled, incomplete or contain errors are not
reported as successful. A failed multi-step workflow is not rolled back.

### Acceptance checks before enabling a customer workflow

1. Confirm the canonical gift record, associations and exact property schema.
2. Confirm the connected account has the custom read, schema read and write grants.
3. In a sandbox, upsert one unique payment key twice and confirm one record ID.
4. Confirm a second payment creates another gift, including recurring instalments.
5. Add the donor role to an existing parent and confirm both roles remain.
6. Link the gift to its Contact/Company and verify the association direction/label.
7. Test invalid options, missing permissions and interrupted requests.
8. Agree how refunds, partial payments and grant approval differ from money received.

This integration supplies actions, not a webhook server or durable event ledger.
The receiver must verify webhook signatures, handle delivery retries and ordering,
and coordinate multi-step side effects. Schema and pipeline setup remain HubSpot
configuration; no customer-specific schema is hardcoded here.

Official references: [object writes and upsert](https://developers.hubspot.com/docs/api-reference/legacy/crm/using-object-apis),
[property metadata and value formats](https://developers.hubspot.com/docs/api-reference/legacy/crm/properties/guide),
[custom objects](https://developers.hubspot.com/docs/api-reference/legacy/crm/objects/custom-objects/guide),
[OAuth scope configuration](https://developers.hubspot.com/docs/apps/developer-platform/build-apps/authentication/scopes).

Read-only live checks for custom-object discovery are included in
`tests/test_hubspot_integration.py`. Set `HUBSPOT_TEST_CUSTOM_OBJECT_TYPE` to a
dedicated test object's type ID and run the documented read-only test command.
Writes require the sandbox acceptance checks below; they are not run automatically.


### Fundraising sandbox acceptance tests

The fundraising live tests use SDK 2.1.0's real `ExecutionContext`, preserving
OAuth injection, response parsing and HTTP errors. A guard rejects writes during
read-only tests and rejects destinations outside `https://api.hubapi.com`.
The older tests retain their existing fixture.

Run read-only discovery/search first:

```bash
python -m pytest hubspot/tests/test_hubspot_integration.py -m "integration and not destructive" -k TestFundraisingCustomObjectReads
```

For write acceptance, prepare a dedicated sandbox custom object with a custom
unique string property, an editable text property, and a multiple-checkbox
property with at least two allowed values. Set `HUBSPOT_SANDBOX_ACCESS_TOKEN`
to a fresh OAuth token for that sandbox, with custom-object read/write and
property-schema read permissions. The tests never fall back to
`HUBSPOT_ACCESS_TOKEN` for writes.

Set `HUBSPOT_TEST_FUNDRAISING_FIXTURE` to JSON using your actual internal names:

```json
{
  "object_type": "2-123",
  "id_property": "test_payment_id",
  "text_property": "test_description",
  "checkbox_property": "test_roles",
  "checkbox_values": ["parent", "donor"],
  "required_properties": {"record_name": "Autohive disposable acceptance record"}
}
```

`required_properties` supplies any other fields required to create that object;
use string values and do not include the three properties under test. Use an
empty object if none are required. Tests validate the configured property
metadata before creating records. They do not create or modify property schemas.

**Warning: this command creates, updates and archives real sandbox records.**
It requires the explicit destructive opt-in and both sandbox settings:

```bash
python -m pytest hubspot/tests/test_hubspot_integration.py -m "integration and destructive" --run-hubspot-destructive -k TestFundraisingSandboxWrites
```

The lifecycle tests read back creates and updates, check checkbox append,
replacement and clearing, and check preservation of unrelated properties.
Upserts with one key must return one record ID; a second key must produce a
different ID. Every key uses a fresh test UUID. Teardown looks up each test key
and archives its record, including after an uncertain create; cleanup errors
fail the test and identify keys needing manual reconciliation. Credentials and
fixture settings left blank are reported as skips, not successful acceptance.
These tests must pass against the configured sandbox before enabling a customer
workflow. Adding them does not itself establish live write verification.

### Complete regression checks

Run the offline suite with a strict **statement coverage** threshold (requires
`pytest-cov` in the prepared test environment):

```bash
python -m pytest hubspot/tests -m unit --cov=hubspot --cov-fail-under=100 --cov-report=term-missing
```

Statement coverage measures executed source lines; it does not prove every
combination of inputs, retries or provider responses. The boundary regressions
also check pagination/deduplication, full write payloads, partial/unfinished
batches, invalid filters, authorization failures and uncertain writes.

The live suite uses the actual SDK transport and auth, with an HTTP spy for
request-count assertions. Mutations require `--run-hubspot-destructive`, the
separate `HUBSPOT_SANDBOX_ACCESS_TOKEN`, and an account whose type is
`DEVELOPER_TEST`. Destructive and strict runs also require a nonblank
`HUBSPOT_TEST_PORTAL_ID`, matched against the token's account before fixture
lookups or mutations. Test-owned lifecycle records are archived during cleanup.
The label-removal regression verifies that removing a named company label keeps
the unlabeled association on that same Lead–Company relationship.

A complete live run must verify all configured actions and must have no skips:

```bash
python -m pytest hubspot/tests/test_hubspot_integration.py -m integration \
  --run-hubspot-destructive --require-all-hubspot-actions \
  --hubspot-action-report=/tmp/hubspot-live-actions.json
```

This mode counts successful action results obtained through real SDK contexts.
The retained `merge_leads` compatibility action must instead return its specific
unsupported-operation error. An invocation that fails, a mocked context, a
missing action or a skipped test cannot satisfy the completeness check. Normal
pytest failures also fail the run.
The JSON report records the pytest exit code and suite outcome; `complete` is
true only when the suite passes, every action is verified and no tests skip.

Prepare the root `.env` using its blank HubSpot entries. In addition to the
existing contact/company/deal/ticket/list/owner/custom-object/catalog fixtures,
the complete run needs:

- `HUBSPOT_RUN_LEAD_TESTS=1` and a Lead-enabled developer test account.
- A static contact list with at least two members and linked tasks.
- `HUBSPOT_TEST_UNSET_SUBJECT_TICKET_ID`: a recent ticket with an actually unset
  subject, not a subject cleared to an empty string.
- `HUBSPOT_TEST_CAMPAIGN_ID`: a campaign with a landing page, form and blog-post
  asset. Their asset lists must contain the configured IDs.
- `HUBSPOT_TEST_MARKETING_EMAIL_ID`: an unsent draft associated with that campaign.
  The live test verifies the draft and its campaign association in the email API.
  Draft visibility in campaign assets differs between apps, so the action must
  preserve the provider's actual asset list, including an empty list.
  It does not send or publish email to populate analytics.
- `HUBSPOT_TEST_TRANSCRIPT_ID`: a stored transcript with speaker/timing/text
  utterances. Its call must be linked to the configured contact and deal and
  appear among their five latest calls.
- `HUBSPOT_TEST_CONVERSATION_TICKET_ID`: a ticket linked to a conversation that
  contains readable message replies. A ticket with notes alone is insufficient.

`get_current_user` is tested with a real owner lookup and the connection metadata
contract supplied directly to the context; this is not an OAuth installation or
refresh test. Keep populated manifests, access tokens and reports out of git.

CI loads the non-secret fixture IDs from `hubspot/tests/teamcity.env`. The connected
account must match `HUBSPOT_TEST_PORTAL_ID`; a mismatch fails before any fixture
lookups or mutations. When this account ID and a sandbox key are configured,
read-only tests also use that key so app-owned fixtures remain accessible; the
read-only HTTP guard still blocks mutations. The complete sandbox runner resolves
`HUBSPOT_SANDBOX_ACCESS_TOKEN=ah:secret` through encrypted AWS Parameter Store and
uses that same dedicated key for reads and writes, including app-owned transcript
fixtures. The key is never stored in the repository. This mode needs the companion
TeamCity runner change; the existing runner continues to exclude write tests.
It reports live test results separately from combined unit + live statement coverage.
For campaign asset tests, set `HUBSPOT_TEST_CAMPAIGN_ASSETS` to a JSON object mapping
`FORM`, `BLOG_POST`, `LANDING_PAGE` and `MARKETING_EMAIL` to their actual asset IDs.
Unconfigured asset/conversation fixtures remain explicit skips in normal mode,
and prevent a successful strict completeness run.

### Call field sandbox regression

Enable call and meeting type tracking in the dedicated test account and configure
two call types. Set `HUBSPOT_TEST_CALL_TYPE` and
`HUBSPOT_TEST_UPDATED_CALL_TYPE` to their internal values in the uncommitted `.env`.
Use `HUBSPOT_SANDBOX_ACCESS_TOKEN` and set `HUBSPOT_TEST_PORTAL_ID` to the
expected developer test account. The read-only live suite can be run with:

```bash
python -m pytest hubspot/tests/test_hubspot_integration.py -m "integration and not destructive"
```

The call regression creates, updates, and archives real data. Run it deliberately
against the dedicated test account:

```bash
python -m pytest hubspot/tests/test_hubspot_integration.py -m "integration and destructive" \
  -k call_fields_create_update_round_trip --run-hubspot-destructive
```

This creates and updates one disposable call, reads the stored properties after
each write, and archives the call during cleanup. It checks direction, outcome,
call type, empty notes, zero duration, and preservation of omitted fields.
