# Canva Integration

Comprehensive Canva integration for managing assets, designs, and folders through the Canva Connect API.

## Overview

This integration provides actions for Canva's Connect API, enabling workflows to:
- Manage and organize assets (images, videos, audio)
- Create and export designs in various formats
- Populate prepared brand templates with text and images, then export as JPEG
- Organize content using folders

## Authentication

This integration uses OAuth 2.0 with PKCE (Proof Key for Code Exchange) for secure authentication. The following scopes are requested:

- `profile:read` - Read the user profile for Get User Profile and the connected-account display
- `asset:read` - View asset metadata
- `asset:write` - Upload, update, and delete assets
- `design:content:read` - View design contents
- `design:content:write` - Create designs and autofill brand templates
- `brandtemplate:content:read` - Read template data fields for autofill
- `design:meta:read` - View design metadata
- `folder:read` - View folder metadata and contents
- `folder:write` - Create, update, and delete folders

## Populate a template and export JPEG

Template filling uses the Canva API and does not require a browser login or Cloudflare challenge. It fills explicitly prepared fields; it is not a general-purpose editor for arbitrary design text.

1. Use a Canva plan with Autofill and brand template access (currently Pro, Teams or Enterprise, including eligible Education/Nonprofits accounts). In Canva, prepare the design's text/image data fields using Bulk Create / Labels and publish it as a brand template. Copy its brand template ID, not an ordinary design ID.
2. Enable `brandtemplate:content:read` on the Canva OAuth application in addition to the existing design scopes. Existing Autohive connections must be reauthorized to grant the new scope. Deployment alone does not extend an existing token's permissions.
3. Call `get_brand_template_dataset` with `brand_template_id`. It returns `dataset`, mapping exact field names to definitions. An empty dataset means the template has no prepared fields. Canva silently ignores unknown names, so always inspect the dataset before filling.
4. Call `autofill_brand_template` with that ID and a `data` object, for example:

   ```json
   {
     "brand_template_id": "YOUR_BRAND_TEMPLATE_ID",
     "title": "Candidate summary",
     "data": {
       "Candidate name": {"type": "text", "text": "Example candidate"},
       "Portrait": {"type": "image", "asset_id": "YOUR_CANVA_ASSET_ID"}
     }
   }
   ```

   `title` is optional (1–255 characters). This action supports text and image fields. Upload images using `upload_asset`, then poll `get_asset_upload_status` for the Canva asset ID. URLs are not asset IDs. Omitted template fields retain their existing content. The source template is preserved; a new design is created.
5. Pass the returned `job_id` to `get_design_autofill_status`. Each call checks once: poll later while `status` is `in_progress`; on `success`, the result includes `design.id`. Failed jobs return an action error. A create response may already contain a completed design.
6. Call `export_design` with `design_id` and `format: "jpg"`, then poll `get_export_status` using its returned `job_id` as `export_id`. Download the resulting URL to save the JPEG.

Recruit Wizard values can be mapped directly into the text fields in step 4. Respect Canva's per-user endpoint limits: 100 dataset reads, 60 autofill submissions and 120 autofill status reads per minute. Do not poll in a tight loop. Permission/plan errors require checking the account, template access and OAuth grant; reconnecting alone cannot add fields to an unprepared template.

Official references: [Autofill guide](https://www.canva.dev/docs/connect/autofill-guide/), [template dataset](https://www.canva.dev/docs/connect/api-reference/brand-templates/get-brand-template-dataset/), [create autofill job](https://www.canva.dev/docs/connect/api-reference/autofills/create-design-autofill-job/), [job status](https://www.canva.dev/docs/connect/api-reference/autofills/get-design-autofill-job/).

Mocked tests cover field validation, request/response contracts, job failures and the JPEG export handoff. Live autofill was not run: it requires a separately authorized Canva account with a prepared brand template and creates a design. To verify after deployment, follow the workflow above with a dedicated test template and confirm the downloaded image contains the supplied values.

## Actions

### User

#### Get User Profile

`get_user_profile` accepts no inputs and returns `profile`, including `display_name` when available. It uses the same profile endpoint as the connected-account display.

#### Get User Capabilities
Get the capabilities available to the authenticated user based on their Canva plan (Free, Pro, Enterprise). Use this to check whether a user has access to premium features (e.g. `export:pro_quality`) before attempting operations that require them.

**Inputs:**
- None

**Outputs:**
- `capabilities`: Array of capability strings available to the user (e.g. `design:content:write`, `export:pro_quality`, `folder:write`)

### Asset Management

#### Upload Asset
Upload an asset (image, video, or audio) to Canva's asset library.

**Inputs:**
- `file` or `files`: File object(s) with base64-encoded content, name, and contentType

**Outputs:**
- `job_id`: Upload job ID for status tracking
- `status`: Initial job status

**Note:** This is an asynchronous operation. Use `get_asset_upload_status` to poll for completion.

#### Get Asset Upload Status
Check the status of an asset upload job and retrieve asset details when complete.

**Inputs:**
- `job_id` (required): Upload job ID from upload_asset action

**Outputs:**
- `status`: Upload status (in_progress, success, failed)
- `asset`: Complete asset details including id, name, tags, thumbnail (only if status is "success")

**Example Response (Success):**
```json
{
  "status": "success",
  "asset": {
    "id": "Msd59349ff",
    "name": "Company Logo",
    "tags": ["branding", "logo"],
    "created_at": 1377396000,
    "updated_at": 1692928800,
    "thumbnail": {
      "width": 595,
      "height": 335,
      "url": "https://document-export.canva.com/..."
    }
  }
}
```

#### Get Asset
Retrieve metadata for a specific asset.

**Inputs:**
- `asset_id` (required): Asset ID

**Outputs:**
- `asset`: Asset metadata including id, name, tags, timestamps

#### Update Asset
Update an asset's name or tags.

**Inputs:**
- `asset_id` (required): Asset ID
- `name` (optional): New name for the asset
- `tags` (optional): New tags for the asset

**Outputs:**
- None (returns an empty result on success)

#### Delete Asset
Delete an asset (moves to trash).

**Inputs:**
- `asset_id` (required): Asset ID

**Outputs:**
- None (returns an empty result on success)

### Design Management

#### Create Design
Create a new blank Canva design using preset types.

**Inputs:**
- `preset_type` (required): Design type - 'doc' (Canva's online text editor), 'whiteboard' (infinite design space), or 'presentation' (for presenting to an audience)
- `title` (optional): Design title (1-255 characters)
- `asset_id` (optional): Image asset ID to insert into the design (currently only supports image assets)

**Outputs:**
- `design`: Created design details including id, title, and URLs

**Example:**
```json
{
  "preset_type": "presentation",
  "title": "Q4 Sales Presentation"
}
```

#### List Designs
List user's Canva designs with optional filtering and sorting.

**Inputs:**
- `query` (optional): Search term to filter designs (max 255 characters)
- `continuation` (optional): Pagination token
- `ownership` (optional): Filter by ownership - `any` (default, owned by and shared with user), `owned` (owned by user), `shared` (shared with user)
- `sort_by` (optional): Sort method - `relevance` (default), `modified_descending`, `modified_ascending`, `title_descending`, `title_ascending`

**Outputs:**
- `designs`: Array of design objects with id, title, timestamps
- `continuation`: Token for next page of results

#### Get Design
Retrieve metadata for a specific design.

**Inputs:**
- `design_id` (required): Design ID

**Outputs:**
- `design`: Design metadata including id, title, timestamps, URLs

#### Export Design
Export a Canva design to various formats.

**Inputs:**
- `design_id` (required): Design ID
- `format` (required): Export format type (pdf, png, jpg, pptx, gif, mp4)
- `export_quality` (optional): Overall export quality - `regular` (default) or `pro` (may fail if user lacks Canva Pro)
- `jpg_quality` (optional): JPG compression quality (1-100, default 85)
- `image_quality` (optional): Quality for PNG/MP4/GIF - orientation_resolution format (e.g., 'horizontal_1080p')
- `paper_size` (optional): PDF paper size for Documents - `a4`, `a3`, `letter`, `legal`
- `width` (optional): Width in pixels (40-25000) for JPG/PNG exports
- `height` (optional): Height in pixels (40-25000) for JPG/PNG exports
- `lossless` (optional): PNG only - export without compression (default true)
- `transparent_background` (optional): PNG only - export with transparency (requires Canva Pro)
- `as_single_image` (optional): PNG only - merge multi-page designs into single image
- `pages` (optional): Array of specific page numbers to export

**Outputs:**
- `job_id`: Export job ID for status tracking

**Note:** This is an asynchronous operation. Use `get_export_status` to poll for completion and retrieve download URLs.

#### Get Export Status
Check the status of a design export job and get download URLs.

**Inputs:**
- `export_id` (required): Export job ID from export_design action

**Outputs:**
- `status`: Export status (in_progress, success, failed)
- `urls`: Array of download URLs for exported files

#### Import Design
Import external design files (PDF, PPTX, etc.) into Canva as editable designs.

**Inputs:**
- `file` or `files`: File object(s) with base64-encoded content, name, and contentType
- `title` (optional): Title for the imported design (uses filename if not provided)

**Outputs:**
- `job_id`: Import job ID for status tracking
- `status`: Initial job status

**Note:** This is an asynchronous operation. Use `get_design_import_status` to poll for completion. Large files may be split into multiple Canva designs.

#### Get Design Import Status
Check the status of a design import job and retrieve imported design details.

**Inputs:**
- `job_id` (required): Import job ID from import_design action

**Outputs:**
- `status`: Import status (in_progress, success, failed)
- `designs`: Array of imported design objects with id, title, urls (only if status is "success")

#### Import Design from URL
Import a design from a publicly accessible URL instead of uploading binary data.

**Inputs:**
- `url` (required): Publicly accessible file URL (1-2048 characters)
- `title` (required): Title for the imported design (1-255 characters)
- `mime_type` (optional): MIME type of the file (auto-detected if omitted)

**Outputs:**
- `job_id`: URL import job ID for status tracking
- `status`: Initial job status (typically "in_progress")

**Example:**
```json
{
  "url": "https://example.com/presentations/sales-report.pptx",
  "title": "Q4 Sales Report",
  "mime_type": "application/vnd.openxmlformats-officedocument.presentationml.presentation"
}
```

**Note:** This is an asynchronous operation. Use `get_url_import_status` to poll for completion.

#### Get URL Import Status
Check the status of a URL import job and retrieve imported design details.

**Inputs:**
- `job_id` (required): URL import job ID from import_design_from_url action

**Outputs:**
- `status`: Import status (in_progress, success, failed)
- `designs`: Array of imported design objects with id, title, urls (only if status is "success")

### Folder Management

#### Create Folder
Create a new folder in Canva.

**Inputs:**
- `name` (required): Folder name
- `parent_folder_id` (optional): Parent folder ID (defaults to root)

**Outputs:**
- `folder`: Created folder details with id and name

#### Get Folder
Retrieve metadata for a specific folder.

**Inputs:**
- `folder_id` (required): Folder ID

**Outputs:**
- `folder`: Folder metadata including id, name, timestamps

#### List Folder Items
List all items (designs, assets, folders) in a folder.

**Inputs:**
- `folder_id` (required): Folder ID
- `continuation` (optional): Pagination token

**Outputs:**
- `items`: Array of items with id, name, and type
- `continuation`: Token for next page of results

#### Update Folder
Update a folder's name.

**Inputs:**
- `folder_id` (required): Folder ID
- `name` (required): New folder name

**Outputs:**
- None (returns an empty result on success)

#### Delete Folder
Delete a folder.

**Inputs:**
- `folder_id` (required): Folder ID

**Outputs:**
- None (returns an empty result on success)

#### Move Item to Folder
Move an item (design, asset, or folder) to a different folder.

**Inputs:**
- `item_id` (required): ID of the item to move (design, asset, or folder)
- `destination_folder_id` (required): Destination folder ID (use 'root' for top level)

**Outputs:**
- None (returns an empty result on success)

**Note:** Video assets cannot be moved.

## Use Cases

### Content Creation Automation
- Automatically create Canva designs from templates
- Upload marketing assets from external sources
- Export designs in multiple formats for distribution

### Asset Management
- Organize uploaded assets into folders
- Tag assets for easy discovery
- Maintain a centralized asset library

### Design Organization
- Organize designs and assets into folder structures
- Move items between folders for workflow management
- Track and search designs by title and modification date

### Design Workflow Integration
- Export designs to various formats (PDF, PNG, PPTX)
- Move designs between folders based on approval status
- Track design creation and modification timestamps

## Error Handling

On success, each action returns its output data directly. When an action fails, it raises an `ActionError` whose message describes the failure (e.g. an invalid ID, missing permissions, or an upstream API error). Autohive surfaces this error to the workflow so it can be handled or retried.

## Pagination

Actions that return lists (list_designs, list_folder_items) support pagination using continuation tokens. When a response includes a `continuation` field, pass it to the next request to retrieve the next page of results.

## Async Operations

Asset uploads and design exports are asynchronous operations. Use the corresponding status-check actions (get_asset_upload_status, get_export_status) to poll for completion.

## Rate Limiting

The Canva Connect API implements rate limiting. This integration handles rate limits automatically through the SDK's error handling and retry mechanisms.

## Version History

- **3.0.0** - Add brand template dataset lookup, text/image autofill, job status and user-profile actions; request template-content read permission (existing connections must reauthorize). Upgrade to SDK `~=2.1.0` and add the package initializer.

- **2.0.0** - Upgraded to Autohive Integrations SDK 2.0.0
  - `context.fetch()` now returns a `FetchResponse`; all response access uses `.data`
  - Failures raise `ActionError` instead of returning `result`/`error` fields in the output
  - No change to action behaviour, inputs, or outputs (other than dropping the internal `result`/`error` fields)
- **1.0.0** - Initial release with asset, design, and folder management actions

## API Reference

For detailed information about the Canva Connect API, visit:
https://www.canva.dev/docs/connect/

## Support

For issues or questions about this integration, please refer to the Autohive documentation or contact support.


## Live test coverage

The live suite defines **25 cases: 17 read-only and 8 destructive** (previously 5 read-only and 3 destructive). Together they exercise all 25 actions when the fixtures in root `.env.example` are configured. Test-case count is not action count or measured line coverage: some cases exercise several actions, and missing fixtures produce explicit skips.

| Area | Live behavior covered |
| --- | --- |
| Account and designs | Connected-account lookup, capabilities, user profile, list/sort/get designs and continuation pagination |
| Existing resources | Read folder metadata, folder contents/pagination, asset metadata and template field definitions |
| Existing jobs | Read upload, export, file-import, URL-import and autofill job status using optional known successful job IDs |
| Write lifecycles | Create/get/export designs; create/read/list/update/delete folders; upload/poll/read/update/delete assets; move a newly created folder and clean it up |
| Autofill | Text-only and text/image template copies, completion polling, generated design lookup, JPG export, signed URL download and JPEG signature verification |
| Imports | Upload a local PDF or import a public file URL and poll for resulting designs |

In a Python 3.13+ environment with this integration's requirements and repository test requirements installed, run the safe suite first:

```bash
python -m pytest canva/tests/test_canva_integration.py -m "integration and not destructive" -v
```

Set `CANVA_ACCESS_TOKEN` to a fresh OAuth access token with the configured scopes; reauthorize/refresh through the Canva OAuth connection when it expires. The test file defaults to the verified test-account root folder and Auckland skyline image ID; `CANVA_TEST_FOLDER_ID` and `CANVA_TEST_ASSET_ID` override these for other accounts. `CANVA_TEST_BRAND_TEMPLATE_ID` must identify a prepared template accessible to the account. Folder/design pagination tests need enough items for a continuation page. The five optional `CANVA_TEST_*_JOB_ID` variables should identify recent, successful jobs; expired jobs are errors, not silently skipped.

**The following command creates, updates and deletes real data. Run deliberately against a dedicated Canva test account:**

```bash
python -m pytest canva/tests/test_canva_integration.py -m "integration and destructive" -v
```

For autofill, configure the prepared brand template ID and exact `CANVA_TEST_TEXT_FIELD`; the image variant also needs `CANVA_TEST_IMAGE_FIELD` and an accessible image `CANVA_TEST_ASSET_ID`. Wrong field names/types fail instead of silently testing an unchanged template. File import requires `CANVA_TEST_IMPORT_FILE` (a small, non-sensitive local PDF); URL import requires `CANVA_TEST_IMPORT_URL` (a public supported file).

Polling is bounded and job failures/timeouts fail the tests. Created folders/assets are cleaned up where IDs are available. **Generated, imported and autofilled designs remain for manual cleanup**, since this integration exposes no design-delete action. Remove designs with the integration-test titles after inspecting them. The JPEG test verifies the file format, not the rendered field text or image placement; visually inspect the generated JPEG to verify template layout/content.

The read-only suite was exercised using a freshly supplied OAuth token: **9 passed, 8 skipped, 8 destructive cases deselected**. The skips cover unavailable template/job fixtures and accounts without continuation pages. Template listing returned HTTP 403 because this grant lacks `brandtemplate:content:read`; the account reports Autofill/brand-template capabilities, but the OAuth app must request the missing scope and the connection must reauthorize before template discovery can run. Destructive cases were collected without execution. No token is stored in the repository. Check pass/skip counts and coverage in each configured live run.
