# Gmail Integration for Autohive

Connects Autohive to the Gmail API to send, read, search, label, and organise email messages, threads, and drafts on behalf of an authenticated user.

## SDK 3 attachment outputs

This version uses `autohive-integrations-sdk~=3.0.0rc1` (currently a release candidate).
`read_email` and full `get_draft` return schema-declared SDK files. Attachments up to
3 MiB retain the inline `name`, `contentType`, `content` response; larger attachments
are uploaded before Lambda returns and use `name`, `contentType`, `key`, `sizeBytes`.
This requires the platform's SDK 3 Lambda wrapper and per-invocation file upload grant.
Missing grants fail with an action error instead of returning oversized attachment bytes.
Repackage and deploy the integration to acquire the SDK 3 wrapper; changing the dependency
alone on an existing deployed function is insufficient.

Gmail attachment retrieval still decodes the complete attachment in memory. Outgoing
send/reply/draft actions also declare SDK file inputs and read their bytes using `File.read()`
before MIME assembly. Inline base64 and platform-resolved URL inputs are handled by the SDK.
Storage-key outputs must be resolved by the platform into an input URL before reuse.
Gmail still assembles and base64url-encodes the complete RFC822 request in memory; this is
not a resumable or streaming Gmail upload. This change does not offload arbitrary
message text or enforce an aggregate budget across multiple small inline attachments.

## Description

This integration provides comprehensive Gmail functionality through Google's Gmail API v1. It supports the full email lifecycle — composing and sending plain-text or HTML messages with attachments, reading and replying to threads, managing drafts, applying and removing labels, and archiving messages.

HTML email bodies are sanitised with [`bleach`](https://github.com/mozilla/bleach) before sending to prevent XSS and to strip disallowed tags/attributes/protocols. A plain-text fallback is generated automatically from the sanitised HTML for maximum email-client compatibility.

Key features:

- Send plain-text or rich-HTML email with attachments, CC, and BCC
- Optional `signature` input on send/reply/draft actions appends a signature to the body with format-appropriate separators
- Reply to threads with automatic recipient and subject handling
- Draft lifecycle: create, update, list, get, send, delete
- Read inbox / all mail with read/unread filtering and pagination
- Read full threads and individual messages (with body, headers, and attachments)
- Time-window filtering via optional `after` / `before` (ISO 8601) inputs on `read_inbox`, `read_all_mail`, and `list_emails_by_label`, plus an optional raw `q` passthrough for power-user Gmail search operators
- Label management: list, create, apply, remove, list-by-label
- List per-send-as default signatures via `list_send_as_signatures`
- Archive and mark as read/unread in batch
- Pagination via `nextPageToken` on all list endpoints
- Token-conscious reads: `read_inbox`, `read_all_mail` and `list_emails_by_label` return 25 emails per page by default, `get_thread_emails` returns the newest 25 messages of a thread by default, and `read_email` converts HTML-only bodies to Markdown-formatted text and returns the body in chunks of up to 20,000 characters (see [Result size limits](#result-size-limits))

## Setup & Authentication

The integration uses Google's platform OAuth 2.0 authentication. Users authenticate through the Google OAuth flow inside Autohive to grant access to their Gmail account.

**Authentication Type:** Platform (Gmail)

**Required Scopes:**

- `https://www.googleapis.com/auth/gmail.modify` — read, compose, send, and permanently delete email is **not** included; the scope allows full mailbox modification (labels, drafts, sending) but excludes permanent deletion of messages.

No additional configuration fields are required as authentication is handled through Google's OAuth 2.0 flow.

## Actions

The integration exposes 22 actions across messages, threads, drafts, labels, and settings.

### Messages

| Action | Description |
|---|---|
| `send_email` | Send a new email (text or HTML) with optional CC/BCC and attachments |
| `read_email` | Retrieve a single message by ID, including body (text/plain part, or HTML converted to Markdown-formatted text; 20,000 characters per call, with `body_offset` to read on), headers, and attachments |
| `read_inbox` | List inbox messages, filtered by read/unread, with pagination (25 per page by default) |
| `read_all_mail` | List messages across the entire mailbox with read/unread filtering and pagination (25 per page by default) |
| `mark_emails_as_read` | Mark one or more messages as read |
| `mark_emails_as_unread` | Mark one or more messages as unread |
| `archive_emails` | Remove messages from the inbox (archive) |
| `get_user_info` | Get profile information for the authenticated Gmail user |

### Threads

| Action | Description |
|---|---|
| `reply_to_thread` | Reply to an existing thread, with text/HTML body, attachments, and optional additional recipients |
| `get_thread_emails` | Retrieve the messages in a thread as snippets, newest 25 by default, with `pageToken` to read older ones |

### Drafts

| Action | Description |
|---|---|
| `create_draft` | Create a new draft, optionally as a reply to a thread/message |
| `update_draft` | Update an existing draft |
| `list_drafts` | List drafts with optional Gmail-search-syntax query and pagination |
| `get_draft` | Retrieve a single draft by ID |
| `send_draft` | Send a previously created draft |
| `delete_draft` | Delete a draft |

### Labels

| Action | Description |
|---|---|
| `list_labels` | List all labels in the mailbox |
| `create_label` | Create a new user label |
| `add_labels_to_emails` | Apply one or more labels to one or more messages |
| `remove_labels_from_emails` | Remove one or more labels from one or more messages |
| `list_emails_by_label` | List messages with a given label, paginated (25 per page by default) |

### Settings

| Action | Description |
|---|---|
| `list_send_as_signatures` | List the user's send-as addresses (primary + aliases) with the signature bound to each as the new-mail default. The Gmail API does not expose the user's full saved-signatures library — only the per-send-as default. |

See [`config.json`](config.json) for the full input/output schema of every action.

## Result size limits

Every action result is read by the calling agent, so the size of a result is a token cost. These limits keep the
message-reading actions small:

- **Page size.** `read_inbox`, `read_all_mail` and `list_emails_by_label` take an optional `maxResults` input. It
  defaults to 25 (`DEFAULT_LIST_MAX_RESULTS`) rather than Gmail's default page of up to 100, and is clamped to 1–500
  (Gmail's maximum). Each listed email is fetched with its own request, so large pages are slower.
  When more emails match, the response includes a `nextPageToken`; pass it back as `pageToken` for the next page.
  Narrowing with `scope` (or `label_names` for `list_emails_by_label`), `after` / `before` or `q` is cheaper than
  paging through everything.
- **Body size.** `read_email` returns the message's `text/plain` part. When there is none, the HTML part is converted
  to Markdown-formatted text with `html2text` (images dropped, links kept). Each call returns at most 20,000 characters
  (`MAX_READ_EMAIL_BODY_CHARS`) of the body. When more remains, the body ends with
  `[Body truncated: N more characters. Call read_email again with body_offset=X to continue.]`, and passing that
  `body_offset` returns the next chunk, so the whole body can be read without gaps or overlap. Attachments in `files`
  are not affected.
- **Thread size.** `get_thread_emails` returns at most 25 messages (`DEFAULT_THREAD_MAX_MESSAGES`) per call, the
  newest first; set `max_messages` (1–100) to change this. Messages are ordered by when Gmail received them, and each
  batch is returned oldest first. `total_messages` gives the size of the whole thread. When older messages remain,
  the response includes a `nextPageToken`; pass it as `pageToken` to get the next older batch. The token marks the
  oldest message returned, so continuing only moves to older messages: replies that arrive in the meantime don't
  shift the position or repeat messages, and deleted messages don't cause skips. Call again without `pageToken` to
  pick up new replies.

The list actions and `get_thread_emails` fetch messages with `format=metadata`, requesting only the `Subject`,
`From`, `To`, `Cc` and `Date` headers, since they only return headers and the snippet.

## HTML Email Notes

When `body_format` is `"html"` on `send_email` / `reply_to_thread` / `create_draft`:

- The HTML body is sanitised by `bleach` against an allow-list of tags, attributes, and protocols.
- **Do not** include `<style>` blocks or `<script>` — they are stripped. Use inline `style="..."` attributes instead.
- A plain-text version is generated automatically from the sanitised HTML and sent as the `text/plain` alternative.

### `<style>` and `<script>` blocks

Both elements are removed **with their contents** before sanitisation. `bleach.clean(strip=True)` removes a
disallowed tag but keeps the text inside it, so a `<style>` block would otherwise be printed in the email body as
literal CSS. An unterminated `<style>` drops everything after it, matching how a real parser treats a raw-text
element.

### Inline CSS policy

Inline `style` declarations are preserved, but only against an allow-list of visual-formatting properties
(`ALLOWED_CSS_PROPERTIES` in `gmail.py`): text and font, colour, `background-color`, the box model, borders,
`box-shadow` and `text-shadow`, and the table and list primitives that email templates rely on.

CSS animations are not supported and cannot be. `animation` requires an `@keyframes` rule and `transition`
requires a state selector, and both need a CSS rule block; `<style>` is not an allowed tag, because email clients
strip stylesheet blocks anyway. That is the reason the schemas ask for inline styles in the first place.

Declarations outside that list are dropped, and the rest of the `style` attribute is kept. Notable exclusions and why:

| Excluded | Reason |
|---|---|
| `background`, `background-image`, `list-style-image`, `cursor`, `border-image` | Take a `url()`, which fetches remote content and leaks the recipient's IP and open time, defeating the client's image blocking |
| `position`, `z-index`, `top`/`right`/`bottom`/`left`, `float`, `clip`, `transform` | Overlay and off-canvas tricks used to hide or spoof content |
| `opacity`, `visibility` | Conceal text from the reader while leaving it in the document |
| `behavior`, `expression`, `-moz-binding`, `filter` | Legacy script-execution vectors |
| `animation`, `transition`, `transform` | Need `@keyframes` or a selector, neither of which can exist in an inline `style` attribute, so they could never do anything |
| `fill`, `stroke`, `fill-opacity`, `stroke-opacity` and the rest of bleach's default SVG set | Outside the allow-list; the opacity variants hide content, and `<svg>` is not an allowed tag |

`CSSSanitizer` also keeps its own default SVG property allow-list independently of `allowed_css_properties`, so that is cleared explicitly (`allowed_svg_properties=[]`); otherwise eight SVG properties would survive despite not being listed below.

A property allow-list alone is not enough, because bleach's `CSSSanitizer` matches property *names* and never
inspects values: `background-color: url(...)` would otherwise survive on an allowed property. `EmailCSSSanitizer`
therefore also rejects any declaration whose value contains `url(`, `expression(`, `-moz-binding`, `javascript:` or
`vbscript:`.

This needs the `css` extra (`bleach[css]`), which pulls in `tinycss2`. Without a CSS sanitiser bleach warns
(`NoCssSanitizerWarning`) and silently empties every declaration, so allowing `style` without one means inline
styling is advertised but never delivered.

## Requirements

Pinned in [`requirements.txt`](requirements.txt):

- `autohive-integrations-sdk~=2.0.0`
- `google-api-python-client`
- `google-auth-httplib2`
- `google-auth-oauthlib`
- `html2text`
- `bleach`

## Usage Examples

**Example 1: Send an HTML email with an attachment**

```json
{
  "to": ["alice@example.com"],
  "cc": ["bob@example.com"],
  "subject": "Q3 report",
  "body": "<p>Hi Alice,</p><p>Please find the Q3 report attached.</p>",
  "body_format": "html",
  "files": [
    {
      "name": "q3-report.pdf",
      "contentType": "application/pdf",
      "content": "JVBERi0xLjQK..."
    }
  ]
}
```

**Example 2: Reply to a thread**

```json
{
  "thread_id": "18dc14a8b32cb7e3",
  "message_id": "18dc14a8b32cb7e3",
  "body": "Thanks — confirmed on our side."
}
```

**Example 3: List unread inbox messages, page through results**

```json
{
  "user_id": "me",
  "scope": "unread",
  "maxResults": 25
}
```

Then on the next call, pass the `nextPageToken` from the previous response:

```json
{
  "user_id": "me",
  "scope": "unread",
  "maxResults": 25,
  "pageToken": "0987654321"
}
```

## Testing

The `tests/` directory follows the public repo testing pattern. Unit tests (`test_*_unit.py`) are auto-discovered by pytest and run in CI; integration tests (`test_*_integration.py`) require live credentials and are opt-in. See the SDK's [writing-unit-tests](https://github.com/autohive-ai/integrations-sdk/blob/master/skills/writing-unit-tests/SKILL.md) and [writing-integration-tests](https://github.com/autohive-ai/integrations-sdk/blob/master/skills/writing-integration-tests/SKILL.md) skills for the full pattern.
