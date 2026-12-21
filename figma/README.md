# Figma

Figma REST API integration for Autohive, using SDK 2.1. Includes 19 actions for design inspection, image export, comments, version history, and published libraries.

## Authentication

Choose **Connect** in Autohive and sign in with Figma. This integration uses the platform-owned **Figma** OAuth provider. The SDK sends the connected account's access token as `Authorization: Bearer ...`; users do not need to paste personal access tokens. The connection displays the Figma user’s email, handle and avatar, using the existing `current_user:read` scope.

The provider must reference a valid, published Figma OAuth application available to public users. The app owner must enable the nine scopes listed in the action table, register Autohive's exact callback URL, and store the matching client secret in AWS Parameter Store. A missing or deleted client ID cannot be repaired by changing scopes or token URLs.

Runtime credential shape (managed by Autohive):

```json
{"auth_type": "PlatformOauth2", "credentials": {"access_token": "<managed-by-platform>"}}
```

Scopes never override the signed-in user's permissions. Reconnect an existing account after adding scopes. The platform exchanges codes at the configured `https://api.figma.com/v1/oauth/token` endpoint and refreshes at Figma's dedicated `https://api.figma.com/v1/oauth/refresh` endpoint, both using HTTP Basic client authentication. Refresh requests send the reusable `refresh_token` as form data. Figma's reusable refresh token must be retained when refresh responses omit it.

## Actions

Inputs marked required must be supplied. Other inputs are optional. Responses preserve Figma's original JSON fields, including metadata and pagination; the output column lists required result fields. Nested nodes and library records retain their original API shape.

| Action | Inputs | Output fields | Token scope |
|---|---|---|---|
| `get_me` | None | `id`, `email`, `handle` | `current_user:read` |
| `get_file` | `file_key` (required), `version`, `depth`, `geometry`, `plugin_data`, `ids`, `branch_data` | `name`, `document` | `file_content:read` |
| `get_file_nodes` | `file_key` (required), `ids` (required), `version`, `depth`, `geometry`, `plugin_data` | `nodes` | `file_content:read` |
| `get_file_metadata` | `file_key` (required) | `file` | `file_metadata:read` |
| `export_images` | `file_key` (required), `ids` (required), `version`, `format`, `scale`, `svg_outline_text`, `svg_include_id`, `svg_include_node_id`, `svg_simplify_stroke`, `contents_only`, `use_absolute_bounds` | `images` | `file_content:read` |
| `get_image_fills` | `file_key` (required) | `images` | `file_content:read` |
| `list_comments` | `file_key` (required), `as_md` | `comments` | `file_comments:read` |
| `create_comment` | `file_key` (required), `message` (required), `comment_id`, `client_meta` | `id`, `message` | `file_comments:write` |
| `delete_comment` | `file_key` (required), `comment_id` (required) | `deleted` | `file_comments:write` |
| `list_file_versions` | `file_key` (required), `page_size`, `before`, `after`, `column`, `secondary_column`, `secondary_before`, `secondary_after` | `versions` | `file_versions:read` |
| `list_file_components` | `file_key` (required) | `meta` | `library_content:read` |
| `list_team_components` | `team_id` (required), `page_size`, `before`, `after` | `meta` | `team_library_content:read` |
| `get_component` | `key` (required) | `meta` | `library_assets:read` |
| `list_file_component_sets` | `file_key` (required) | `meta` | `library_content:read` |
| `list_team_component_sets` | `team_id` (required), `page_size`, `before`, `after` | `meta` | `team_library_content:read` |
| `get_component_set` | `key` (required) | `meta` | `library_assets:read` |
| `list_file_styles` | `file_key` (required) | `meta` | `library_content:read` |
| `list_team_styles` | `team_id` (required), `page_size`, `before`, `after` | `meta` | `team_library_content:read` |
| `get_style` | `key` (required) | `meta` | `library_assets:read` |

## Usage and pagination

All file-based actions accept either a file key or a full HTTPS Figma URL in `file_key`. Paste a Design, legacy File, FigJam Board, Slides or Prototype link directly; branch links resolve to the branch key for file inspection. Published file components, component sets, and styles use the main file key from a branch URL. Supply the main file key if entering a raw key for these three actions. For example, `https://www.figma.com/design/AbC123/Example?node-id=1-2` resolves to `AbC123`. The integration extracts the key locally and sends credentials only to the fixed Figma API host. Node IDs in `ids` accept both API form (`1:2`) and copied-link form (`1-2`). A URL’s selection query does not override explicit action inputs; supply `ids` for node reads and exports. Asset `key` values are published component/style keys, not node IDs. Team IDs come from their corresponding browser URLs.

Example inputs:

```json
{"file_key": "https://www.figma.com/design/AbC123/Example", "depth": 2}
```

```json
{"file_key": "AbC123", "ids": ["1:2"], "format": "png", "scale": 2}
```

```json
{"file_key": "AbC123", "message": "Please review", "client_meta": {"node_id": "1:2", "node_offset": {"x": 20, "y": 30}}}
```

`create_comment` supports unpinned comments, canvas points `{x, y}`, node-relative points `{node_id, node_offset: {x, y}}`, and replies using a root `comment_id`. Region comments are not exposed. Only comments authored by the token owner can be deleted.

Team library and version actions return one page per call. Supply **either** `before` **or** `after`, using the cursor from the previous response. Team library cursors are in `meta.cursor`. Version responses preserve `pagination`; extract the opaque before/after value from its links (including timestamps) and pass it with any `column`, `secondary_column`, `secondary_before` and `secondary_after` values to the next call. The integration never fetches arbitrary pagination URLs. File versions allow `page_size` 1-50; team libraries allow 1-1000. Other list endpoints above are unpaginated.

`export_images` returns an `images` map of node IDs to temporary URLs; null values mean that node could not be rendered. `get_image_fills` returns image reference URLs under `images`. Figma's endpoint reference and OpenAPI definition disagree about whether the provider wraps this map in `meta`; the action accepts both shapes, exposes a stable top-level `images` map, and retains provider metadata when present. The live image-fill test records the observed shape without printing URLs or credentials. Download exported files before their URLs expire; these actions return URLs rather than Autohive file objects.

Published component/style endpoints return published assets, which may be empty even when unpublished assets exist in the document. General canvas creation and editing are not exposed by these REST actions. The old `GET /v1/teams/:team_id/projects` and `GET /v1/projects/:project_id/files` endpoints are deprecated in favour of `GET /v2/teams/:team_id/folders` and `GET /v2/folders/:folder_id/files`. Project/folder browsing actions are intentionally omitted: Figma restricts `projects:read` and `folders:read` endpoints to private OAuth apps, so they cannot serve arbitrary Autohive customers.

## API and troubleshooting

- Base URL: `https://api.figma.com/v1`.
- [REST API reference](https://developers.figma.com/docs/rest-api/), [personal access tokens](https://developers.figma.com/docs/rest-api/personal-access-tokens/), [scopes](https://developers.figma.com/docs/rest-api/scopes/).
- Comment creation is attempted once. If the response is lost, check the file for the comment before retrying.
- [Rate limits](https://developers.figma.com/docs/rest-api/rate-limits/) vary by endpoint, seat, and resource plan. HTTP 429 returns an action error with `Retry-After` when supplied; SDK 2.1 does not automatically retry rate-limit errors. Wait for that delay before retrying.
- 401/403: check the OAuth connection, scopes, and the user's access to the team/file. 404: verify the file key, team ID, or published asset key.
- Use `depth`, `ids`, and metadata-only reads to avoid unnecessarily large documents.
- Expected API failures return `ActionError`; invalid inputs are rejected by the SDK before making a request. Unexpected infrastructure exceptions follow SDK error handling.

## Development

From the repository root, with Python 3.13+ and an activated virtual environment:

```bash
hiveup --version
hiveup validate --base-ref origin/master figma
hiveup test figma
```

Fetch the PR target ref before validation. Install the Python HiveUp CLI from a local Tooling build as described in the repository’s CONTRIBUTING.md.

Unit tests mock SDK `FetchResponse` objects and require no credentials.

## Live API tests

The live suite defines coverage for all **17 read-only actions**. Live cases for **Get File**, **Get File Nodes** and **Export Images** are temporarily skipped because the dedicated Starter fixture's Tier 1 quota is unsuitable for repeated suite runs. Their dependent historical/consistency cases and missing-file check are also skipped. Metadata has an independent active test that does not read the document. File-style listing and style-detail cases are temporarily skipped because that fixture cannot publish styles. Team-style listing and pagination remain active. Reinstate the Tier 1 cases after the retry period with a sustainable fixture, and the two file-style cases after published styles are available. These explicit deferrals are reported as skips, not successful verification; unexpected authentication, permission and rate-limit errors in active cases still fail. Live tests for **Create Comment** and **Delete Comment** are temporarily skipped following internal discussion and agreement. Their separate destructive lifecycle test is retained with an unconditional pytest skip marker; setting the destructive opt-in does not override this skip. Mocked unit coverage for both write actions remains active, and the actions remain available in the integration (19 actions total).

The live fixture uses the real SDK `ExecutionContext` for OAuth injection, response parsing, HTTP errors and session cleanup. Its subclass adds request pacing, mutation guards and cleanup bookkeeping; it does not replace the HTTP transport. Every response in an executed live test comes from the real Figma API. Identical reads are reused within one run to reduce rate-limit consumption. OAuth authentication uses `FIGMA_ACCESS_TOKEN` (preferred over the optional local PAT); TeamCity obtains it from the dedicated platform OAuth **Figma** test connection. Locally, set it in an uncommitted root `.env`. Refresh expired OAuth tokens through that connection; never commit tokens or paste them into PRs.

### Local authentication and platform prerequisites

Local read-only API testing can use a personal access token independently of platform OAuth. Generate a scoped personal access token in the dedicated Figma test account's **Settings > Security > Personal access tokens** and give it the eight read scopes in the action table. Add `file_comments:write` only when preparing an approved destructive run. Store it only in your uncommitted root `.env` as `FIGMA_PERSONAL_ACCESS_TOKEN`. Do not paste it into chat, source code or PRs. The test adapter uses `X-Figma-Token` for this local fallback; the shipped integration remains platform OAuth. If `FIGMA_ACCESS_TOKEN` is also set, the adapter uses OAuth instead, so it cannot silently hide a broken OAuth token.

PAT tests can verify real API payloads and action behavior. They do **not** verify OAuth consent, callback routing, code exchange, platform credential storage or refresh. Verify those platform behaviors separately against an environment containing the Figma provider/refresh changes and shared popup fixes. The merged platform changes are [Autohive#6571](https://github.com/Autohive-AI/Autohive/pull/6571) and [Autohive#6628](https://github.com/Autohive-AI/Autohive/pull/6628); merging or deploying them does not establish a successful live connection. Local checks do not require changing beta/production configuration. Destructive API tests still require separate approval before running, even when their fixture and opt-in are configured.

TeamCity continues to use its platform OAuth connection; the local PAT option does not bypass its provider/secret setup. It requires these fixture references, to be provisioned by the authorised owner for a dedicated test account:

| Reference | Value needed (keep values out of PRs/chat) |
|---|---|
| `/integration-testing/figma/FIGMA_TEST_FILE_KEY` | Dedicated seeded design file key |
| `/integration-testing/figma/FIGMA_TEST_NODE_ID` | Small renderable frame's colon-form node ID |
| `/integration-testing/figma/FIGMA_TEST_TEAM_ID` | Dedicated team ID with published library fixtures |

The runtime client-secret path `/integrations/figma/client-secret` is separate from these test-fixture references. Do not overwrite it with a PAT. Public OAuth requires a Figma-approved public app, the matching client credentials, the nine enabled scopes, the exact callback URL and the deployed platform changes. Confirm that Connect completes, the connection is saved, an action succeeds and refresh retains a usable connection. A successful SQL update alone does not verify those behaviors.

Provision a dedicated Figma test account with all nine scopes and these fixtures:

| Variable | Required fixture |
|---|---|
| `FIGMA_PERSONAL_ACCESS_TOKEN` | Optional local scoped PAT when OAuth is unavailable; never a client secret. Omit it from active TeamCity configuration. |
| `FIGMA_TEST_FILE_KEY` | A Figma Design file with a page, a small renderable frame, an image fill, a permanent seeded comment, and at least two saved versions. Create the frame before saving those versions. Publish at least one component, component set, and style from this file. |
| `FIGMA_TEST_NODE_ID` | The small renderable frame's API ID, such as `1:2`. The suite exports and downloads PNG, JPG, SVG and PDF prefixes to check actual content. |
| `FIGMA_TEST_TEAM_ID` | Team visible to that account with at least **two published components, two component sets, and two styles**, so page-size-one calls can prove pagination across distinct pages. |
| `FIGMA_TEST_COMMENT_FILE_KEY` | A separate disposable file where the test account may create and delete comments; used only for destructive tests. |
| `FIGMA_RUN_DESTRUCTIVE_TESTS` | Set to `1` only for a deliberate destructive run; unset or `0` otherwise. |

Every variable, including `FIGMA_ACCESS_TOKEN` and `FIGMA_PERSONAL_ACCESS_TOKEN`, has a blank entry in root `.env.example`. `figma/tests/teamcity.env` references fixture values through `ah:secret` so internal test fixture identifiers stay out of this public repository. An administrator must provision those references and connect the test OAuth account before TeamCity can execute the suite. Missing credentials/fixture variables skip cleanly locally; a configured but empty or unsuitable fixture fails with setup guidance instead of passing on empty lists.

Run the safe read-only suite first:

```powershell
python -m pytest figma/tests/test_figma_integration.py -m "integration and not destructive" -v -rs
```

**Currently deferred:** the following command selects the retained write lifecycle, but pytest skips it under the agreement above. To reinstate live write testing, the skip marker must first be removed in a reviewed change.

**Warning: once reinstated, this command creates and deletes real comments and replies. Use only a dedicated disposable file.** It also requires `FIGMA_RUN_DESTRUCTIVE_TESTS=1` in local `.env` or the environment:

```powershell
python -m pytest figma/tests/test_figma_integration.py -m "integration and destructive" -v -rs
```

The lifecycle creates a unique root comment and reply, verifies both by listing, deletes them, and verifies absence. Fixture teardown tracks successful POSTs before SDK validation and retries cleanup for all remaining created IDs even if a test fails. Cleanup failures fail teardown and identify leftover comment IDs. It never deletes pre-existing comments. TeamCity's default read-only run excludes this lifecycle and keeps the opt-in disabled.

Figma's API limits depend on the account's seat and the plan containing the requested resource. Use a dedicated fixture in a paid plan where the test account has a Full or Dev seat. A paid seat elsewhere does not increase a Starter fixture's quota. Starter resources and View/Collab seats have monthly Tier 1 limits, so they cannot support regular full-suite runs. Uncached Tier 1 file/node reads and renders are spaced seven seconds apart across the suite to stay below ten requests per minute; this pacing does not overcome monthly limits. A 429 fails the test and surfaces the retry delay rather than being counted as a skip. Respect that delay before rerunning affected requests. See the [current rate-limit table](https://developers.figma.com/docs/rest-api/rate-limits/) for plan and seat limits. Run against stable fixtures, without concurrent edits, comment changes or library publications. A collected or skipped suite is not evidence of live verification: record actual pass/skip counts and resolve missing fixtures before approval.
