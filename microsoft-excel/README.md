# Microsoft Excel Integration

Read, write, and manipulate Excel workbooks stored in OneDrive for Business or SharePoint via Microsoft Graph API.

## Features

- List and search Excel workbooks in OneDrive/SharePoint
- Read and write cell ranges using A1 notation
- Manage worksheets (create, delete, list)
- Work with Excel tables (create, read, add/update/delete rows)
- Sort and filter data
- Apply formatting (font, fill, alignment, number format)

## Requirements

- Microsoft 365 account with OneDrive for Business or SharePoint
- OAuth 2.0 authentication via Microsoft 365
- Only `.xlsx` files are supported (not `.xls`)

## Authentication

This integration uses platform authentication with Microsoft 365 OAuth 2.0.

Required scopes:
- `Files.Read` - Read access to workbooks
- `Files.ReadWrite` - Read and write access to workbooks
- `Files.ReadWrite.All` - Read and write files the user can access across SharePoint libraries
- `offline_access` - Refresh token support

## SharePoint workbooks

Every action accepts an optional `drive_id`, the Microsoft Graph drive ID of the
SharePoint document library containing the workbook. Omit it to use the connected
user's OneDrive, as before. A `site_id` is not needed when `drive_id` is known.

Use the file's Graph **driveItem ID** as `workbook_id`, not its SharePoint list item
ID or browser URL. You can obtain the library's drive ID from the file's
`parentReference.driveId`, or list the site's libraries with
`GET /sites/{site-id}/drives` using a connection permitted to discover sites.

List workbooks in a SharePoint folder:

```json
{
    "drive_id": "b!example-library-id",
    "folder_path": "Registers/Chocolate Gifting",
    "name_contains": "Register"
}
```

`folder_path` is relative to that library's root; do not include the site URL or
library name. Listing returns direct child `.xlsx` files, not a recursive search.
Each returned workbook includes `id` and `drive_id`; pass both to later actions.
For pagination, pass `next_page_token` as `page_token` and keep the same drive and
folder inputs.

Read a SharePoint workbook (use the same `drive_id` when writing or formatting):

```json
{
    "drive_id": "b!example-library-id",
    "workbook_id": "01EXAMPLEFILEID",
    "worksheet_name": "Register",
    "range": "A1:D10"
}
```

Requests use `/drives/{drive_id}/items/{workbook_id}/workbook/...` when a drive is
specified. The connected account must have access to the library and Edit access
for writes. SharePoint access requests delegated `Files.ReadWrite.All`. The backend
Microsoft Excel OAuth provider must request this scope too; existing connections
must reconnect after deployment to obtain a token containing it.

If a workbook returns `404 itemNotFound`, verify that its `drive_id` and driveItem
ID belong together. For access errors, check the Excel connection's consent and
the connected user's library permissions separately; a working SharePoint
connection does not establish the Excel connection's permissions.

## Actions

| Action | Description |
|--------|-------------|
| `excel_list_workbooks` | Find accessible Excel workbooks in OneDrive/SharePoint |
| `excel_get_workbook` | Retrieve workbook properties including worksheets, tables, and named ranges |
| `excel_list_worksheets` | List all worksheet tabs in a workbook |
| `excel_read_range` | Read cell values from a specified range |
| `excel_write_range` | Write values to a specified cell range |
| `excel_list_tables` | List all tables in a workbook or worksheet |
| `excel_get_table_data` | Read all rows from a table including headers |
| `excel_add_table_row` | Append one or more rows to an existing table |
| `excel_create_worksheet` | Add a new worksheet tab |
| `excel_delete_worksheet` | Remove a worksheet |
| `excel_create_table` | Convert a range to an Excel table |
| `excel_update_table_row` | Update values in an existing table row |
| `excel_delete_table_row` | Remove a row from a table |
| `excel_sort_range` | Sort a range by specified columns |
| `excel_apply_filter` | Apply filter to a table column |
| `excel_clear_filter` | Clear filters from a table |
| `excel_get_used_range` | Get the range that contains data in a worksheet |
| `excel_format_range` | Apply formatting to a cell range |

## Usage Examples

### List Workbooks
```json
{
    "name_contains": "Sales Report",
    "page_size": 10
}
```

### Read Range
```json
{
    "workbook_id": "01ABC123...",
    "worksheet_name": "Sheet1",
    "range": "A1:D10"
}
```

### Write Range
```json
{
    "workbook_id": "01ABC123...",
    "worksheet_name": "Sheet1",
    "range": "A1:C3",
    "values": [
        ["Name", "Email", "Status"],
        ["John Doe", "john@example.com", "Active"],
        ["Jane Smith", "jane@example.com", "Pending"]
    ]
}
```

### Add Table Rows
```json
{
    "workbook_id": "01ABC123...",
    "table_name": "SalesData",
    "rows": [
        ["2024-01-15", "Product A", 150],
        ["2024-01-16", "Product B", 200]
    ]
}
```

### Format Range
```json
{
    "workbook_id": "01ABC123...",
    "worksheet_name": "Sheet1",
    "range": "A1:D1",
    "format": {
        "font": {
            "bold": true,
            "color": "#FFFFFF",
            "size": 12
        },
        "fill": {
            "color": "#4472C4"
        },
        "horizontalAlignment": "Center"
    }
}
```

## API Reference

This integration uses the [Microsoft Graph Excel API](https://learn.microsoft.com/en-us/graph/api/resources/excel).

### Limitations

- Only works with OneDrive for Business and SharePoint (not consumer OneDrive)
- Only `.xlsx` files are supported
- Large range operations (>5M cells) should be avoided
- Sessions expire after 5-7 minutes of inactivity

## Automated tests

Mocked regression tests cover all 18 actions with default OneDrive and explicit
drive IDs, pagination, folder paths, and errors. These run in normal unit-test CI:

```sh
hiveup test microsoft-excel
```

Live tests use the actual SDK context and the environment variables documented
in root `.env.example`. Install this integration's pinned requirements plus
`requirements-test.txt` in a Python 3.13 environment. For existing-file read-only
checks, set `MICROSOFT_EXCEL_ACCESS_TOKEN`, `MICROSOFT_EXCEL_TEST_WORKBOOK_ID` and,
for SharePoint, `MICROSOFT_EXCEL_TEST_DRIVE_ID`. Then run:

```sh
python -m pytest microsoft-excel/tests/test_microsoft_excel_integration.py -m 'integration and not destructive'
```

The read-only suite checks folder discovery and pagination, name filtering, all
range render modes, used-range limits, worksheet-scoped tables, and missing-file
errors. Table data selection and pagination are also checked when the fixture
contains a table. Use a dedicated folder with fewer than 100 items for the CI
workbook. These tests run in the standard TeamCity live-test job and contribute
to its reported live coverage.

To exercise all 18 actions against disposable workbooks, use a dedicated test
account and set `MICROSOFT_EXCEL_TEST_DRIVE_ID` to its SharePoint test library:

```sh
python -m pytest microsoft-excel/tests/test_microsoft_excel_integration.py -m 'integration and destructive'
```

This runs default OneDrive, explicit OneDrive and explicit SharePoint modes. Each
creates a uniquely named folder with two XLSX fixtures, verifies pagination and
written values, and deletes its own files/folder in cleanup. Missing credentials
or fixture IDs are reported as skips. Live writes are excluded from normal CI.


### SDK 2.1 upgrade

Version 1.0.0 uses `autohive-integrations-sdk~=2.1.0`. Successful action outputs
contain the action data; failures use the SDK's `ActionError` result instead of
`result: false` and `error` output fields. Callers should check the SDK result
type rather than the removed `result` flag. This contract change is why the
integration moves from 0.x to 1.0.0.

The delegated `Files.Read`, `Files.ReadWrite`, and `Files.ReadWrite.All` scopes
support file discovery, Excel workbook operations, and SharePoint library access.
They are used by the Graph file/workbook endpoints. Existing connections must
reconnect after the provider permission update to consent to SharePoint access.
