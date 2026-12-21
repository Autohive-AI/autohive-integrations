# Integrations by Autohive

This repository hosts Autohive integrations made and maintained by the Autohive team.

## Getting Started

- 📖 **[Building Your First Integration](https://github.com/autohive-ai/integrations-sdk/blob/release/2.1.0/docs/manual/building_your_first_integration.md)** — tutorial and patterns for released SDK 2.1.0
- 🧭 **[Integration Engineering Charter](integration-engineering-charter.md)** — principles for API understanding, safe permissions, testing, documentation, and review readiness
- ✅ **[Validation & CI](https://github.com/autohive-ai/autohive-integrations-tooling)** — tooling that checks every PR (tooling repo)
- 🤝 **[Contributing](CONTRIBUTING.md)** — PR process, local setup, and CI details for this repo

## Integrations

### ActiveCampaign

[active-campaign](active-campaign): ActiveCampaign is an email marketing and CRM platform used by marketing teams to send and manage EDM campaigns. The integration provides 7 actions covering email campaign performance metrics, contact management, contact activity history, and list segmentation. Campaign actions return derived open rate, click rate, and bounce rate calculated from raw send data, making it easy to track and compare performance across sends. Supports custom API key authentication. Ideal for EDM performance analysis, contact engagement tracking, audience segmentation, and marketing reporting workflows.

### Agno Data Agent

[agno-agent](agno-agent): AI data agent that answers natural language questions about your data via an [Agno AgentOS](https://docs.agno.com/agent-os/api) agent, providing insights not just query results. Sends a query to a configured AgentOS agent — which discovers the database schema, writes and executes SQL, and interprets the results — and parses the streamed SSE response, with automatic retry on transient gateway errors. Includes 1 action. Supports custom authentication (base URL, optional bearer token, agent ID), so it works with any Agno AgentOS deployment.

### Discord

[discord](discord): Discord integration for reading and posting in server channels via the Discord REST API v10. Supports listing the channels of the connected server, reading channel message history with paging, sending messages either standalone or as threaded replies, and adding or removing reactions using Unicode or custom emoji. Every channel-scoped action verifies the target channel belongs to the authorized server before acting, so a workflow cannot reach into an unrelated guild. Acts as a bot: the user installs Autohive's Discord bot through platform OAuth (`bot` scope), and calls authenticate with the bot's own token, meaning capability is governed by the bot's channel permissions. Includes 5 actions: list_channels, get_message_history, send_message, add_reaction, and remove_reaction. Ideal for team notification automation, channel monitoring, and community engagement workflows.

### Notion

[notion](notion): Enhanced integration with Notion API featuring comprehensive workspace management capabilities. Supports searching pages and databases, querying database entries with advanced filtering, creating and managing pages, updating page properties, retrieving and modifying block content, and managing database schemas. Includes robust error handling and pagination support for large datasets.

### RSS Reader 

[rss-reader-feedparser](rss-reader-feedparser): **[UNSUPPORTED]** Legacy RSS reader that reads RSS feeds using the `feedparser` library directly. Kept for reference only; use `rss-reader-atoma-ah-fetch` for maintained RSS feed workflows. Includes 1 action.

[rss-reader-atoma-ah-fetch](rss-reader-atoma-ah-fetch): Reads RSS and Atom feeds using `atoma` and the `autohive-integration-sdk`'s `fetch()` method for HTTP requests.

Supports basic HTTP authentication and Bearer token authentication via the SDK.

### API Call

[api-call](api-call): Generic API integration for making HTTP GET and POST requests to any API endpoint. Supports custom headers, query parameters, and request bodies with automatic Content-Type handling for JSON. Uses the SDK's `context.fetch()` method for HTTP requests. Features flexible body handling with `json_body` and `body` input options and an ActionResult return type. Its existing SDK 1.x implementation returns response bodies but uses fallback status codes and empty response headers; see its [known limitations](api-call/README.md#known-limitations). Includes 2 actions covering GET and POST requests. No authentication configuration required — target API credentials are passed via custom headers. Ideal for connecting to APIs without dedicated integrations, webhook testing, and custom API workflow automation.

### Google Ads

| google-ads | Google Ads integration for managing campaigns, ad groups, ads, keywords, and reporting | OAuth2 |

[google-ads](google-ads): Comprehensive Google Ads integration with full CRUD operations for campaigns, ad groups, ads, keywords, and Keyword Planner functionality. Supports account discovery (list accessible accounts with details), campaign management (create, update, remove campaigns with budget and bidding strategy configuration), ad group operations (create, update, remove ad groups with CPC bid control), responsive search ad creation with multiple headlines and descriptions, keyword management (add, update, remove keywords with match type support), and negative keyword management at both campaign and ad group levels. Includes extensive reporting capabilities: campaign metrics, ad group metrics, ad metrics, keyword metrics, search terms report, and active ad URLs retrieval. Features Keyword Planner integration for generating keyword ideas, retrieving historical metrics with monthly search volumes, and forecasting keyword performance with budget projections. Supports OAuth2 platform authentication with Google Ads API scopes, Manager Account (MCC) support via login_customer_id, flexible date range filtering (YYYY-MM-DD_YYYY-MM-DD, 'last 7 days', DD/MM/YYYY), and billing cost tracking with ActionResult. Includes 24 actions covering account access, campaign CRUD, ad group CRUD, ad CRUD, keyword CRUD, negative keywords, metrics retrieval, and keyword planning. Ideal for advertising automation, campaign management, performance monitoring, and keyword research workflows.

### Google Analytics

[google-analytics](google-analytics): Google Analytics 4 (GA4) integration for accessing analytics data, reports, and metrics through the Analytics Data API. Supports running customized reports with dimensions and metrics, real-time analytics for monitoring active users and current activity in the last 30 minutes, metadata discovery for exploring available dimensions and metrics, and batch processing for running multiple reports in a single API call. Features OAuth2 authentication with Analytics Data API scope, flexible date range filtering (absolute YYYY-MM-DD and relative formats like "7daysAgo"), pagination support with limit and offset, and access to all GA4 event data including common dimensions (country, city, deviceCategory, browser, pagePath, eventName) and metrics (activeUsers, sessions, screenPageViews, bounceRate, conversions, engagementRate). Includes 4 actions for standard reports, real-time data, metadata retrieval, and batch report execution. Ideal for analytics workflows, data analysis, reporting automation, and business intelligence.

### Bitly

[bitly](bitly): URL shortening and link management integration with Bitly API v4 for creating, managing, and tracking shortened links. Supports quick URL shortening, advanced bitlink creation with custom back-halves and tags, link retrieval and updates, expanding bitlinks to original URLs, and listing bitlinks by group. Features click analytics (detailed counts by time unit and summaries), group management, and organization access. Uses OAuth 2.0 platform authentication with automatic token handling. Includes 12 actions covering user info, link management (6 actions), click analytics (2 actions), and groups/organizations (3 actions). Ideal for marketing automation, link tracking, campaign analytics, and URL management workflows.
### Google BigQuery

[bigquery](bigquery): Google BigQuery integration for serverless data warehouse operations, SQL queries, and dataset management. Supports query execution with standard and legacy SQL dialects, dry run for cost estimation, dataset lifecycle management (create, list, get, delete), table operations with schema management, time partitioning, and clustering, streaming data inserts, and job monitoring. Features OAuth2 platform authentication, automatic row parsing from BigQuery's nested response format, pagination for large result sets, and support for all BigQuery data types including RECORD, JSON, and GEOGRAPHY. Includes 14 actions covering queries, datasets, tables, jobs, and project discovery. Ideal for data warehousing, analytics automation, ETL pipelines, and business intelligence workflows.

### Box

[box](box): Manages files and folders in Box cloud storage. Supports listing shared folders, searching files, downloading file contents, uploading files, and browsing folder contents with recursive support. Uses OAuth2 authentication.

### Lightspeed Retail X-Series

[lightspeed](lightspeed): Lightspeed Retail X-Series integration with 13 read actions for account details, outlets, products and families, inventory, sales, customers, suppliers, and stock orders. Includes 3 write actions to create and update customers and create OPEN supplier stock orders with items. Supports page cursors, receipt and customer search, explicit partial-order errors, and writes without automatic retries. Uses platform OAuth with the scopes required by these actions.

### Dropbox

[dropbox](dropbox): Cloud file storage integration with Dropbox API v2 for comprehensive file and folder management. Supports folder listing with recursive browsing and cursor-based pagination, file and folder metadata retrieval, temporary download link generation (valid for 4 hours), file uploads with conflict handling modes (add, overwrite), folder creation, and complete file operations (delete, move, copy with autorename support). Features OAuth 2.0 authentication with automatic token management and support for mounted folders. Includes 8 actions covering file browsing, metadata access, uploads, and file organization. Ideal for file synchronization, backup workflows, document management, and cloud storage automation.

### Canva

[canva](canva): Comprehensive Canva integration for managing assets, designs, folders, and brand templates through the Canva Connect API. Supports uploading and managing assets (images, videos, audio), creating and exporting designs in various formats (PNG, JPG, PDF, PPTX, etc.), organizing content with folders, and accessing brand templates for Enterprise users. Features OAuth 2.0 with PKCE authentication, asynchronous job tracking for uploads and exports, pagination support for large datasets, and complete CRUD operations across all resource types. Includes 18 actions covering asset management, design creation and export, folder organization, and brand template access. Ideal for content creation automation and asset management workflows.

### Calendly

[calendly](calendly): Scheduling and appointment management integration with Calendly API v2 for managing scheduled events, event types, invitees, availability, and webhooks. Supports user information retrieval, event type discovery (list and get event type details), scheduled event management (list, get, cancel events with filtering by date, status, and invitee email), invitee tracking (list and get invitee details with questions and answers), availability checking (get available times for event types, user busy times, and availability schedules), organization membership listing, webhook management (list, get, create, delete webhook subscriptions), and routing form operations (list forms, get details, list submissions). Features OAuth 2.0 platform authentication with access based on subscription level (Free, Standard+, Teams/Enterprise), URI-based resource references, and pagination support. Includes 20 actions covering users, event types, scheduled events, invitees, availability, organization, webhooks, and routing forms. Ideal for scheduling automation, calendar integration, appointment tracking, and meeting management workflows.

### CarJam

[carjam](carjam): New Zealand vehicle lookup with a user-provided Developer API key. Includes a paid production vehicle action with optional PPSR, RUC history, fuel data and warnings, plus a service status action that is not paid. All additional lookup options are off by default. Supports the free CarJam test environment. See the integration README for charges and data-use restrictions.

### Circle

[circle](circle): Comprehensive integration with Circle.so community platform for managing posts, members, spaces, and events. Features searching and creating posts with markdown-to-TipTap conversion, member management with email search and profile access, space discovery and filtering by type, event tracking for upcoming/past community events, and comment operations for engagement. Includes comprehensive error handling, pagination support, and access to community-wide information and statistics.

### ClickUp

[clickup](clickup): Comprehensive project management integration with ClickUp API v2 for task management, list organization, and team collaboration automation. Supports full CRUD operations for tasks (create, get, update, delete, list with filtering by status, assignees, and pagination), lists (create in folders or spaces, get, update, delete), and folders (create, get, update, delete, list). Includes space management (get space details, list spaces in workspace), team/workspace discovery, and comment operations (create, get, update, delete task comments with markdown support). Features OAuth 2.0 authentication with automatic token management, priority levels (Urgent, High, Normal, Low), assignee management, due dates with timestamps, tag support, and subtask handling. Includes 22 actions covering tasks, lists, folders, spaces, teams, and comments. Ideal for task automation, project organization, workflow management, and team collaboration workflows.

### Coda

[coda](coda): Coda integration for managing documents, pages, tables, and rows. Supports full CRUD operations for docs (list, get, create, update, delete) and pages (list, get, create with HTML/Markdown content, update metadata, delete). Includes table and column discovery (list tables/columns, get table/column details) and complete row management (list with filtering/sorting, get, upsert with keyColumns, update, delete single/multiple). Features Bearer token authentication, pagination support, async processing (HTTP 202 responses), multiple value formats (simple/rich), and comprehensive error handling. Ideal for document automation, content management, and data synchronization workflows.

### Core Inspection

[core-inspection](core-inspection): Read-only access to jobs, clients, equipment and inspection results, including reports and certificate downloads. Uses custom authentication with a Core Inspection site API email and password over HTTP Basic.

### ElevenLabs

[elevenlabs](elevenlabs): Text-to-speech and speech-to-text integration with ElevenLabs API for voice generation, audio transcription, and audio management. Supports converting text to realistic speech with customizable voice settings, transcribing audio/video files using ElevenLabs Scribe with word-level timestamps and speaker diarization, browsing voices, managing transcripts, and monitoring subscription usage. Features 10 actions (1 paid, 9 free) covering text-to-speech, speech-to-text, voice management, history, and account. Uses API key authentication. Ideal for content creation, audiobook narration, voiceovers, meeting transcription, and automated audio/transcription workflows.

### Figma

[figma](figma): Read design files and nodes, export images, manage comments, browse file versions, and retrieve published components, component sets, and styles. Includes 19 actions and uses platform-managed Figma OAuth authentication.

### Fergus

[fergus](fergus): Field service job management integration with Fergus for automating maintenance partner (MP) work order workflows. Supports creating draft and non-draft jobs from inbound work orders, updating and finalising draft jobs, retrieving completed job and invoice data for BCTI (Buyer Created Tax Invoice) reporting, searching customers and sites by name, and listing technicians for job assignment. Features Personal Access Token authentication, draft job workflow (create → update → finalise), pagination with cursor support, and free-text search across jobs, customers, and sites. Includes 9 actions covering the full inbound MP-to-Fergus flow and outbound Fergus-to-MP reporting flow. Ideal for trade and field service businesses managing work orders from multiple maintenance partners.

### Fathom

[fathom](fathom): Conversation intelligence integration with Fathom AI for accessing meeting recordings, transcripts, and team data. Supports listing and filtering meeting recordings with advanced search capabilities by date range, participants, domains, and meeting type, retrieving full transcripts with speaker attribution and timestamps, accessing team and team member information, and comprehensive pagination support for all endpoints. Features OAuth 2.0 authentication with public_api scope and integration with Fathom's video meeting recording and transcription platform. Includes 4 actions covering meeting data access, transcript retrieval, and team management. Ideal for meeting analytics, conversation intelligence workflows, and automated report generation from meeting data.
### Eventbrite

[eventbrite](eventbrite): Comprehensive event management integration with Eventbrite API v3 for managing events, venues, attendees, orders, and ticket classes. Supports full event lifecycle management (create, update, delete, publish, unpublish, cancel, copy events), venue operations (create, update, list venues with address management), ticket class management (create, update, delete ticket types with pricing and quantity controls), order tracking by event or organization with status filtering, attendee management with check-in status, and category browsing. Features OAuth2 platform authentication with scopes for events, orders, attendees, venues, organizations, and user data. Includes 28 actions covering user info, organizations, events, venues, orders, attendees, ticket classes, and categories. Ideal for event automation, ticketing workflows, attendee tracking, and venue management.

### Front

[front](front): Customer service integration for Front's communication platform. Supports comprehensive inbox and conversation management, including listing and accessing inboxes, managing conversations and messages, creating new messages and replies through channels, accessing message templates for consistent responses, and managing conversation assignments and tags. Features channel-based message creation, conversation filtering, teammate and tag management, and complete message lifecycle operations for customer support workflows.

### Ghost

[ghost](ghost): Ghost CMS integration for reading and managing posts, pages, members, and newsletters through the Ghost Content API and Admin API. Supports listing and fetching posts, pages, tags, authors, site settings, and membership tiers via the Content API (read-only, no auth token required for public content). Write operations use the Admin API with per-request JWT authentication: create and update posts and pages, upload images to Ghost's media library, create and update members with label and newsletter subscription management, and trigger newsletter email delivery to subscribers. Features custom authentication with API URL, Content API key, and Admin API key (id:secret format), structured Ghost error parsing for actionable error messages, and conflict detection via updated_at timestamps on all write operations. Includes 8 read actions and 7 write actions covering the full content and membership lifecycle. Ideal for content automation, newsletter workflows, and membership management.

### Gong

[gong](gong): Integrates with Gong's conversation analytics platform to access call recordings, transcripts, and user data. Supports listing and searching calls, retrieving detailed call information and transcripts with speaker mapping, and managing user accounts. Includes comprehensive error handling and date filtering capabilities.

### Grammarly

[grammarly](grammarly): Comprehensive writing analysis integration with Grammarly API for quality assessment, AI detection, plagiarism checking, and analytics automation. Supports analyzing documents for writing quality with detailed scores (engagement, correctness, delivery, clarity), detecting AI-generated content with confidence scores and percentage metrics, checking for plagiarism against billions of sources with originality scores, and retrieving user analytics for team usage tracking (active days, sessions, improvements, AI prompt usage). Features OAuth 2.0 client credentials authentication with automatic token management, asynchronous job processing with status polling, 30-day result retention, and pagination support for analytics. Includes 7 actions covering Writing Score API (2 actions), Analytics API (1 action), AI Detection API (2 actions, Beta), and Plagiarism Detection API (2 actions, Beta). Supports multiple file formats (.doc, .docx, .odt, .txt, .rtf) with 4MB maximum file size. Ideal for content quality automation, academic integrity compliance, AI content verification, and team productivity tracking workflows.

### GUIDEcx

[guidecx](guidecx): GUIDEcx is a customer onboarding and implementation platform where work is organised as projects containing phases, milestones and tasks, each belonging to a customer. The integration provides 27 actions covering onboarding reporting (list and get projects, list phases, milestones and tasks), project structure creation (create projects with an inline customer, phases, milestones and tasks, respecting the phase/milestone/task hierarchy), task management (update status, due date, assignee or priority), task dependencies (list, add, remove), collaboration (post notes to a task), the project team (list project members and workspace members, list roles, unassign a member), time tracking (search time records, list time categories, log time against a task or project), webhook subscriptions (list, create, update and delete) and customer lookup. Supports custom authentication with a GUIDEcx Open API user-based bearer token, generated under Company Settings -> Open API by a workspace admin. All list actions expose limit/offset pagination with an exact `has_more` flag, and filtering favours the portable status categories over workspace-specific status labels. Ideal for onboarding status reporting, surfacing overdue or stuck tasks, event-driven automation via webhooks, and keeping GUIDEcx progress in sync with other systems.

### Google Looker

[google-looker](google-looker): Looker business intelligence integration with Looker API for accessing dashboards, executing queries, and managing data models. Supports listing and retrieving dashboards with full metadata, executing LookML queries against explores with dimensions and measures, running raw SQL queries against database connections, and browsing available models and connections. Features custom authentication and comprehensive error handling for enterprise analytics workflows.

### Xero

[xero](xero): Comprehensive Xero accounting integration with OAuth 2.0 authentication. Features retrieving available tenant connections, creating and updating sales invoices and purchase bills, attaching files to invoices/bills, contact search, and comprehensive financial reporting (aged payables/receivables, balance sheet, P&L, trial balance). Includes chart of accounts access, payment records, bank transactions, robust error handling, and rate limiting.

### Zoho CRM

[Zoho](Zoho): Comprehensive Zoho CRM integration providing full customer lifecycle management capabilities. Supports complete CRUD operations across all major CRM modules including contacts, accounts, deals, leads, tasks, events, and calls, with notes management across all 7 modules. Features lead-to-deal conversion workflows, advanced relationship queries, hierarchical account structures, activity tracking, and custom COQL query execution. Includes OAuth 2.0 authentication, robust error handling, pagination support, and 54 distinct actions covering sales pipeline management, customer onboarding, and CRM automation workflows.

### Pipedrive

[pipedrive](pipedrive): Pipedrive CRM integration for managing deals, contacts, organizations, activities, and sales pipelines. Supports API token authentication. Supports full CRUD operations for deals (sales opportunities) with values, currencies, and expected close dates. Features complete contact management (persons) with email and phone information, organization management with company details, activity tracking for tasks, calls, meetings, deadlines, emails, and lunch meetings with scheduling and duration tracking. Includes note management with HTML formatting support, pipeline and stage discovery for sales workflow configuration, and universal search across all items (deals, persons, organizations, products) with exact match and custom field search capabilities. Features API token authentication, pagination support for large datasets (up to 500 items per request), and comprehensive filtering options by user, status, and custom filters. Comprises 30 actions covering deals, persons, organizations, activities, notes, pipelines, stages, and search. Ideal for sales pipeline management, customer relationship tracking, activity scheduling, and CRM automation workflows.

### Perplexity

[perplexity](perplexity): Web search integration powered by Perplexity's AI search API. Search the web and get ranked, structured results with titles, URLs, snippets, and dates. Supports content depth control (quick, default, detailed extraction), geographic filtering by country, multi-query search (up to 5 queries per request), and configurable result limits (1-20). Requires a `PERPLEXITY_API_KEY` environment variable. Includes 1 action for web search. Ideal for real-time web research, competitive intelligence, content curation, and market research automation.

### Facebook Pages

[facebook](facebook): Comprehensive Facebook Pages integration for managing social media presence through the Graph API v21.0. Supports page discovery, full post lifecycle (create, retrieve, schedule, delete) with text, photo, video, and link content types, comment management (read, reply, hide/unhide, like/unlike, delete), and page/post-level analytics. Features scheduled posting (10 min to 75 days ahead) with ISO 8601 and Unix timestamp support. Uses a multi-file structure pattern for maintainability with separate action modules. Includes OAuth2 authentication with comprehensive page permissions. Tested.

### Reddit

[reddit](reddit): Connect workflows to Reddit with automated engagement capabilities. Search posts across subreddits with customizable filtering options and automatically post comments to join conversations. Includes authentication via Reddit OAuth with read and submit permissions, comprehensive post data extraction, and support for brand monitoring and community engagement workflows.

### Retail Express

[retail-express](retail-express): Retail Express POS and retail management integration for accessing products, inventory, customers, orders, and outlets through the Retail Express REST API v2.1. Supports current inventory levels by product and outlet, including available, stock-on-hand, allocated, on-order, picked, received, requested, faulty, and in-transit quantities, plus inventory movement history with before, delta, and after values for reconciliation and auditing. Includes 12 actions covering products, inventory, customers, orders, and outlets. Uses custom API key authentication with automatic bearer-token exchange. Ideal for stock visibility, incremental inventory synchronisation, multi-outlet reporting, and retail operations workflows.

### App and Business Reviews

[app-business-reviews](app-business-reviews): Review aggregation integration powered by SerpAPI. Access reviews from Apple App Store (iOS apps), Google Play Store (Android apps), and Google Maps (business locations) through a single integration. Supports searching for apps and places, fetching reviews with advanced sorting and filtering, pagination for large datasets, and automatic ID resolution from names. Features customizable sort orders (newest, most helpful, rating-based), platform filtering for Android apps, and flexible location-based searches. Includes comprehensive error handling with helpful Place ID guidance and single API key authentication for all three review sources.

### Supadata

[supadata](supadata): Video transcription integration that extracts text transcripts from social media videos using the Supadata API. Supports YouTube, TikTok, Instagram, and X (Twitter) platforms with timestamped SRT-format output. Ideal for content analysis, accessibility features, and creating searchable text archives from video content.

### Heartbeat

> ⚠️ **Unsupported** — this integration is no longer maintained by the Autohive team and is not guaranteed to work. Use at your own risk.

[heartbeat](heartbeat): **[UNSUPPORTED]** Connects to Heartbeat.chat community platform for comprehensive access to channels, threads, comments, users, and events. Supports retrieving channel information, managing thread discussions, creating and viewing comments, accessing user profiles, and viewing community events. Includes full CRUD operations for community engagement and content management. Supports API key authentication.

### Humanitix

[humanitix](humanitix): Event management integration with Humanitix Public API v1 for retrieving events, orders, tickets, and attendee check-ins. Supports API key authentication. Supports event retrieval (single event by ID or paginated list with date filtering), order retrieval with buyer details and payment status, ticket access with attendee information and check-in status filtering, attendee check-in and check-out operations with scanning message support, and tag retrieval for event categorization. Features API key authentication, location override with ISO 3166-1 alpha-2 country codes, pagination support (up to 100 results per page), and date-time filtering with ISO 8601. Includes 6 actions covering events, orders, tickets, check-in/check-out, and tags. Ideal for event operations, attendee tracking, and ticketing workflows.

### HeyGen

[heygen](heygen): AI-powered video avatar integration for creating realistic talking avatar videos. Supports generating AI photo avatars, creating and training avatar groups, generating new looks, creating videos with avatars and voice synthesis, and checking generation/video status. Includes voice and avatar discovery, motion and sound effects, and avatar group management. Features 19 actions with API key authentication.

### Instagram

[instagram](instagram): Comprehensive Instagram Business/Creator integration for managing posts, comments, and insights via the Instagram Graph API v24.0. Supports account information retrieval, content publishing (images, videos, reels, carousels, stories), comment moderation (read, reply, hide/unhide, delete), and advanced analytics for both account and post performance. Features Business Login for Instagram authentication with granular permissions, media container polling for reliable publishing, and support for alt text on images. Includes 8 actions covering account management, content creation, comment engagement, and insights retrieval. Rate limits scale with account reach (4800 × impressions per 24hrs) with 100 posts per day publishing limit.

### Gmail

[gmail](gmail): Comprehensive Gmail integration for sending, reading, searching, labelling, and organising email messages, threads, and drafts via the Gmail API v1. Supports plain-text and rich-HTML messages with attachments (HTML sanitised via `bleach` with auto-generated plain-text fallback), thread replies, full draft lifecycle (create/update/list/get/send/delete), label management (list/create/apply/remove/list-by-label), inbox and all-mail listing with read/unread filtering, batch mark-as-read/unread, and archive operations. Pagination supported on every list endpoint via `nextPageToken`. Uses Google platform OAuth 2.0 with the `gmail.modify` scope. Includes 21 actions across messages, threads, drafts, and labels.

### Google Calendar

[google-calendar](google-calendar): Integrates with Google Calendar API for comprehensive calendar and event management within Autohive workflows. Supports listing accessible calendars, creating and managing calendar events (both timed and all-day), attendee management, and event lifecycle operations. Features secure OAuth2 authentication and pagination support for large event datasets.

### Google Forms

[google-forms](google-forms): Google Forms integration for creating and managing forms and reading submitted responses through the Forms API v1. Supports form creation with `auto_publish` control (sets the `unpublished` query parameter so the returned `responder_uri` accepts submissions immediately, correctly handling Google's 2026-06-30 default-flip cutoff), form retrieval with full info/settings/items/metadata, title and description updates, publish/unpublish with `accepting_responses` toggle, question authoring for text (short-answer, paragraph), multiple choice (`RADIO`, `CHECKBOX`, `DROP_DOWN`), and linear scale with anchor labels, item deletion by 0-based index, a `batch_update_form` escape hatch for raw `Request` objects, and paginated response listing plus single-response retrieval. Uses Google platform OAuth 2.0 with `forms.body` and `forms.responses.readonly` scopes via the upstream `google-api-python-client` SDK. Includes 11 actions covering form lifecycle, question authoring, and response reading. Ideal for survey automation, feedback collection workflows, and response analysis.

### Harvest

[harvest](harvest): Time tracking and project management integration with Harvest API for logging work hours, managing projects, clients, and teams. Supports creating and managing time entries with running timers, listing and filtering time entries by project, client, user, and date range, managing projects and clients, tracking tasks and team members, and comprehensive resource management operations. Features OAuth2 authentication, flexible time logging (manual hours or running timers), pagination support for large datasets, and full CRUD operations for time entries. Includes 10 core actions covering time tracking workflows, project organization, and team collaboration.

### Google Sheets

[google-sheets](google-sheets): Connects to Google Sheets and Drive APIs to list accessible spreadsheets, read and write A1 ranges, append rows, apply formatting, freeze panes, run batch updates, and duplicate spreadsheets. Uses Google OAuth2 platform authentication with appropriate scopes for Sheets and Drive.

### Math Solver

[math_solver](math_solver): Symbolic algebra, calculus, matrix operations, geometry, statistics, and probability using SymPy. No authentication required. Version 2.0.0 uses a restricted math parser and disables legacy custom Python execution.

### Microsoft Dynamics 365 Business Central

[microsoft-business-central](microsoft-business-central): Business Central Online inventory, purchasing, billing and finance integration. Includes 36 actions for purchase order creation and removal, inventory movements, recorded-cost reorder estimates, baseline stock forecasts, client invoices and credits, receivables/payables aging, posted ledger entries, dimensions, trial balance and income statement. Uses platform OAuth with a dedicated Business Central provider.

### Microsoft Excel

[microsoft-excel](microsoft-excel): Comprehensive integration with Microsoft Excel workbooks stored in OneDrive for Business or SharePoint via Microsoft Graph API. Supports listing and searching Excel workbooks, reading and writing cell ranges using A1 notation, worksheet management (create, delete, list), full table operations (create, read, add/update/delete rows), sorting and filtering data, and applying formatting (font, fill, alignment, number format). Features named range access, used range detection, and support for both workbook-level and worksheet-level table operations. Uses OAuth2 platform authentication with Microsoft 365 and Files.ReadWrite scope. Ideal for automating Excel-based workflows, data extraction, reporting automation, and spreadsheet manipulation.

### Google Tasks

[google-tasks](google-tasks): Google Tasks API integration for comprehensive task management within Autohive workflows. Supports listing and accessing task lists, and full CRUD operations for tasks including creating tasks with due dates and notes, managing subtasks with parent-child relationships, updating task status and properties, repositioning tasks, and filtering by completion status and date ranges. Features secure OAuth2 authentication, pagination support for large task collections (up to 2,000 lists and 20,000 tasks per list), and comprehensive error handling for productivity and workflow automation.

### Google Business Profile

[google-business-profile](google-business-profile): Connects to Google My Business API for comprehensive business profile and review management. Supports listing business accounts and locations, reading customer reviews with ratings and comments, replying to customer reviews professionally, and managing review interactions. Features secure OAuth2 authentication with Google Maps Reviews provider and comprehensive error handling for reputation management workflows.

### Microsoft Copilot 365

[Microsoft Copilot 365](microsoft365): Comprehensive integration with Microsoft Copilot 365 services including Outlook, OneDrive, Calendar, SharePoint, and intelligent meeting scheduling through Microsoft Graph API. Supports email management (send, draft, threaded reply drafts with reply-all and extra recipients, reply, forward, search, attachment download) with a `fields` parameter on `list_emails` to return metadata-only responses for large inbox scans, calendar operations (create, update, list events with date filtering), smart meeting scheduling (findMeetingTimes for mutual availability, getSchedule for free/busy lookups, list and search meeting rooms, check room availability with conflict detection), OneDrive file operations (search, upload, read with automatic PDF conversion for supported documents), SharePoint access (search sites, discover subsites, list document libraries, browse folder contents, search and read documents), and contact management. Features binary-safe file downloads, Graph pagination, encoded resource paths, multi-drive SharePoint support, timezone-aware calendar queries, and OAuth2 permissions including Calendars.Read.Shared and Place.Read.All. Comprises 36 actions.

### Microsoft Planner

[microsoft-planner](microsoft-planner): Comprehensive task and project management integration with Microsoft Planner via Microsoft Graph API v1.0 for organizing team work within Microsoft 365 groups. Supports complete plan lifecycle management (create, update, delete, list plans within groups), bucket organization for task categorization, full CRUD operations for tasks with assignments, due dates, priorities, categories, and progress tracking, and checklist operations within tasks. Features user lookup and search by email, group membership listing, task filtering by plan/bucket/user, task details management including descriptions and references, and board format customization for different views (assigned-to, bucket, progress). Includes automatic ETag management for optimistic concurrency control, proper assignment formatting with user GUIDs, data cleaning for read-only fields, and OAuth2 authentication with Tasks.ReadWrite and Group.ReadWrite.All scopes. Comprises 36 actions covering groups, users, plans, buckets, tasks, checklists, and board formatting. Ideal for team collaboration, project planning, task tracking, and workflow automation across Microsoft 365 workspaces.

### Microsoft Word

[microsoft-word](microsoft-word): Word document management integration via Microsoft Graph API for reading, creating, and manipulating .docx files stored in OneDrive for Business, SharePoint, or Group drives. Supports document listing with name filtering, document metadata retrieval, content extraction in text/HTML/markdown formats, document creation with optional templates, content updates with formatting preservation, text insertion at specific locations, paragraph management, find-and-replace operations with case sensitivity and whole-word matching, PDF export with save-to-drive option, and table extraction as structured data. Features secure XML parsing with defusedxml for XXE attack prevention, URL-encoded path handling for injection protection, parallel API calls for performance, streaming zip processing for memory efficiency, exponential backoff for polling operations, and OAuth2 authentication with Files.Read and Files.ReadWrite scopes. Includes 10 actions covering document lifecycle, content manipulation, and format conversion. Ideal for document automation, template-based generation, content processing, and workflow integration with Microsoft 365.

### Microsoft PowerPoint

[microsoft-powerpoint](microsoft-powerpoint): Comprehensive PowerPoint integration (via Microsoft Graph API) for reading, creating, and manipulating presentations in OneDrive/SharePoint via Microsoft Graph API. Supports listing and searching .pptx files with filtering, retrieving presentation metadata including author and timestamps, accessing slide thumbnails in multiple sizes, creating new presentations from scratch or templates, full slide CRUD operations (add, update, delete slides with layout and content control), exporting presentations to PDF format, and generating slide images. Features the python-pptx library for slide content manipulation (title, body text, speaker notes), automatic file download/upload for modifications, thumbnail API integration, and OAuth2 authentication with Files.Read, Files.ReadWrite, and User.Read scopes. Includes 10 actions covering presentation discovery, metadata access, slide management, content editing, and export operations. Ideal for marketing automation, sales deck generation, training content management, and programmatic presentation workflows.

[missive](missive): Missive is a collaborative team inbox that unifies email, SMS, WhatsApp, and live chat into shared conversations. The integration covers conversations, messages, drafts, posts, contacts, and analytics. Supports custom API token authentication (requires Missive Productive plan or higher). Ideal for automating team inbox workflows, managing customer conversations, syncing contacts, and generating analytics reports.


### Spreadsheet Tools

[spreadsheet-tools](spreadsheet-tools): Tools for working with spreadsheet files including conversion to JSON format with automatic header sanitization and type inference. Supports Excel (.xlsx/.xls) and CSV file formats. Features automatic data type detection, header sanitization for valid JSON property names, duplicate header handling, and UTF-8/BOM encoding support. Ideal for data transformation, spreadsheet parsing, and converting tabular data into structured JSON for workflow automation.

### Asana

[asana](asana): Project management integration with Asana API v1.0 for task and team collaboration automation. Supports complete task lifecycle management (create, get, update, list, delete tasks with assignees, due dates, and completion tracking), full project CRUD operations (list, get, create, update, delete projects with team associations and archiving), section organization (list, create, update sections, move tasks between sections for board/column workflows), team communication (create and list comments/stories on tasks), and subtask creation for breaking down complex work. Features Personal Access Token authentication with Bearer token headers, Asana data object wrapper handling, GID-based resource identification, and flexible task filtering. Includes 17 comprehensive actions covering tasks, projects, sections, comments, and subtasks. Ideal for workflow automation, task capture from external sources, project template creation, team collaboration, and productivity tracking across workspaces.

### Lumin PDF

[lumin-pdf](lumin-pdf): Lumin PDF is a cloud-based PDF editing and eSignature platform. The integration provides 17 actions covering workspace management, document uploading (PDF, DOCX, XLSX, PPTX and more), template-based document generation, agreement creation, and the full signature request lifecycle — sending requests directly or from templates, tracking status, generating embedded signing links, sending reminders, downloading signed documents, and cancelling requests. Uses API Key authentication. Ideal for contract automation, eSignature workflows, and end-to-end document signing processes.

### Mailchimp

[mailchimp](mailchimp): Mailchimp email marketing integration with Marketing API v3.0 for managing mailing lists, audience members, and email campaigns. Supports complete list management (create, get, list audiences), member operations (add, update, get members with merge fields and tags), and campaign management (create, get, list campaigns with status filtering). Features OAuth2 authentication with dynamic data center resolution, automatic rate limiting with retry logic (max 10 simultaneous connections), MD5 subscriber hash generation, and pagination support for large datasets. Includes 10 actions covering audience management, subscriber lifecycle, and email campaign workflows.

### Monday.com

[monday-com](monday-com): Project and workflow management integration with Monday.com GraphQL API for managing boards, items, updates, and team collaboration. Supports board discovery with columns and groups (list with filtering by board kind: public, private, share), complete item management (retrieve items with column values and cursor-based pagination, create items with optional group assignment, update item column values), update operations (create comments and updates on items), and user management (list workspace users with team associations and admin status). Features platform OAuth authentication, GraphQL API with flexible querying, pagination support (page-based for boards/users, cursor-based for items), column value management for custom fields, comprehensive error handling, and workspace-wide access. Includes 6 actions covering board management, item lifecycle operations, commenting workflows, and user discovery. Ideal for task automation, project tracking, team collaboration, and workflow management.

### Google Chat

[google-chat](google-chat): User-authenticated Google Chat integration for messaging and space management. Supports sending and managing messages with threading and @mentions, creating and managing Chat spaces, listing and reacting to messages with emojis, managing space memberships, and finding direct message conversations. Features 13 actions including full CRUD operations for messages, space management, reaction support, and OAuth2 authentication with user context. Ideal for team communication automation, notification workflows, and Chat bot alternatives using user credentials.

### Google Search Console

[google-search-console](google-search-console): Comprehensive Google Search Console integration for accessing search analytics, URL inspection, sitemap management, and site verification data. Supports querying search performance data with dimensions (query, page, country, device, date) and metrics (clicks, impressions, CTR, position), advanced filtering and grouping, listing verified sites with permission levels, inspecting individual URLs for index status and mobile usability, and managing sitemaps with submission status tracking. Features OAuth2 authentication, pagination support for large datasets (up to 25,000 rows per request), support for both URL-prefix and Domain properties, and comprehensive error handling. Includes 5 actions covering search analytics queries, site listing, URL inspection, and sitemap management. Ideal for SEO automation, search performance monitoring, and website health tracking workflows.

### HubSpot CRM

[hubspot](hubspot): Comprehensive HubSpot CRM integration for managing contacts, companies, deals, support tickets, tasks, marketing emails, and campaigns through HubSpot's CRM v3, Lists 2026-03, v4 Associations, Marketing v3, and Conversations APIs. Supports complete contact management with email history, company CRUD with property discovery, deal pipeline management with UTC date handling and fetch_all pagination, support ticket management with conversation threading, note management (create, update, delete with multi-object associations), task management (`create_task`, `get_task`, `list_tasks`, `update_task`, `delete_task`), lists/segments with member exports and adding or removing static-list members, v4 Associations API for contacts, companies, and deals, call and meeting transcript retrieval (including Google Meet via the Calling Transcripts API), marketing email listing with statistics, and campaign browsing with performance analytics. Features OAuth 2.0 platform authentication with 16 HubSpot scopes, intelligent pagination, rate limiting for high-volume operations, and comprehensive search and filtering. Includes 54 actions across contacts, companies, deals, tickets, notes, tasks, lists, associations, marketing, calls/meetings, properties, and owners. Ideal for CRM automation, sales pipeline analytics, customer support workflows, and marketing campaign monitoring.

### Hacker News

[hackernews](hackernews): Read-only integration with the official Hacker News API for fetching tech news, discussions, and community content. Supports retrieving top, best, and new stories, Ask HN discussions, Show HN project showcases, and YC job postings. Features story detail fetching with threaded comment trees (configurable depth), user profile lookup with karma scores, and LLM-optimized output with ISO timestamps and pre-computed HN URLs. Includes 8 actions with concurrent batch fetching for performance. No authentication required (public API, no rate limits). Ideal for daily tech news digests, community monitoring, and curated report generation.

### Google Docs

[google-docs](google-docs): Comprehensive integration with Google Docs API v1 for document creation, content formatting, and document analysis. Supports creating new documents, retrieving full document content and structure, inserting plain text paragraphs, inserting markdown-formatted content with automatic styling (headings H1-H6, bold, italic), applying text formatting (bold, italic, font size, colors), parsing document structure to identify headings and paragraphs, and executing complex batch update operations. Features OAuth2 authentication, markdown-to-Google Docs style conversion, and 6 core actions for document automation workflows.

### Freshdesk

[freshdesk](freshdesk): Help desk integration with Freshdesk API v2 for complete customer support operations. Supports ticket management (create, list, get, update, delete tickets with priority and status control), contact management (full CRUD operations for customer contacts with company associations), company management (create and manage organizations with domain associations), and conversation tracking (list ticket conversations, add private notes for agents, create public replies to customers). Features custom API key authentication with automatic Basic Auth encoding, pagination support for all list operations, and robust error handling. Ideal for automating support workflows, ticket routing, customer communication, and help desk operations.

### Freshsales

[freshsales](freshsales): CRM integration with Freshsales (Freshworks) for complete sales pipeline operations. Supports contact management (full CRUD with view-based listing and related-record embedding), sales account management (create and manage organizations), deal management (full CRUD with pipeline, stage, and amount control), task management (create, filter by status, complete, and delete tasks), appointment scheduling (create and manage appointments attached to CRM records), and note taking (attach notes to contacts, accounts, or deals). Also provides list-view discovery and global search across entities. Features custom API key authentication with token headers, automatic default-view resolution for list operations, pagination and sorting support, and robust error handling. Ideal for automating sales workflows, pipeline management, and CRM data operations.

### Doc Maker

[doc-maker](doc-maker): Word document automation integration with markdown-first content creation and intelligent template filling. Supports creating professional documents from markdown syntax, safely filling templates with context-aware placeholder detection, find-and-replace operations with safety checks, and adding images, tables, and formatted content. Features LLM-optimized responses, stateless file streaming for AWS Lambda deployment, and comprehensive safety mechanisms to prevent unintended content corruption. No authentication required.

### Slide Maker

[slider](slider): PowerPoint automation integration with markdown-first content creation and intelligent template filling (via python-pptx). Supports creating professional presentations from markdown syntax with two powerful modes: auto-layout for automatic vertical content flow and granular mode for precise positioning control. Features safe template filling with placeholder metadata support (font size, color, formatting), find-and-replace with automatic font sizing and safety checks, chart creation (column, line, pie, bar, area, scatter), image insertion, and intelligent overlap detection. Includes markdown support for headings (H1-H6), bullets, tables, blockquotes, and code blocks. Features stateless file streaming for AWS Lambda deployment, comprehensive positioning validation, and graceful error handling. No authentication required.

### Float

[float](float): Comprehensive resource management and project scheduling integration with Float API for team capacity planning, time tracking, and project coordination. Supports full CRUD operations for team members (people) with roles, departments, rates, and availability management. Includes complete project lifecycle management with client associations, budgets, timelines, and team assignments. Features task/allocation scheduling across team members, time off management with leave types, logged time tracking with billable hours, and client relationship management. Provides access to organizational structure (departments, roles), account settings, project stages, phases, milestones, and expenses. Includes comprehensive reporting capabilities (people utilization, project analytics) with date range filtering. Features 60 actions covering all Float API v3 endpoints, custom API key authentication with required User-Agent header, connected account information display, pagination support (up to 200 items per page), rate limiting awareness (200 GET/min, 100 non-GET/min), field filtering, sorting, modified-since sync capabilities, and ActionResult return type for cost tracking. Ideal for resource planning, capacity management, project scheduling, time tracking workflows, and team utilization analysis.

### Salesforce

[salesforce](salesforce): Salesforce is the world's leading CRM platform for managing sales pipelines, customer relationships, and activity tracking. This integration provides 7 focused actions covering record search via SOQL, single-record retrieval and update, task and event listing with filters, and human-readable summaries of task and event records. Supports OAuth 2.0 (platform) authentication. Ideal for sales automation, CRM data updates, and surfacing task and event activity within workflows.

### Shopify Admin

[shopify-admin](shopify-admin): Connects Autohive to Shopify's GraphQL Admin API for backend store management. Includes 25 actions covering customers, orders, products and variants, inventory levels, locations, shop details, draft orders, and fulfillments. Supports listing and retrieving resources, customer search and management, product creation and updates, inventory changes, order creation and cancellation, draft-order management, and fulfillment tracking. Uses credentials from a merchant-owned Shopify app through Shopify's client credentials grant.

### Shopify Storefront

[shopify-storefront](shopify-storefront): Connects to the Shopify Storefront API to manage customer-facing e-commerce operations. Supports searching and retrieving products and collections, full cart management (create, update, discounts, gift cards, buyer details, notes), customer authentication, store content (policies, pages, blog articles, menus), and product recommendations and predictive search.

### Stripe

[stripe](stripe): Comprehensive payment and billing integration with Stripe API for managing customers, invoices, invoice items, subscriptions, products, prices, and payment methods. Supports full customer lifecycle management (create, list, get, update, delete) with address and metadata support. Features complete invoice workflow including draft creation, finalization, sending via email, payment processing, and voiding. Includes invoice item management for adding line items with quantities, unit amounts, and descriptions. Provides subscription management (create, update, cancel with trial periods and proration), product catalog operations (create, update, list products), price management (one-time and recurring pricing), and payment method handling (list, attach, detach). Supports OAuth authentication via Stripe Apps Marketplace and API key authentication (test and production keys). Features pagination with cursor-based navigation, filtering by customer/status/date, and multi-currency support. Includes actions covering customers, invoices, invoice items, subscriptions, products, prices, and payment methods. Ideal for billing automation, subscription management, and payment processing workflows.

### Substack

[substack](substack): Read-only Substack integration for browsing publications, posts, and comments using Substack's public internal APIs. Supports listing a publication's post archive with sorting and keyword filtering, fetching full post content including body HTML, searching publications across the entire Substack platform, searching posts within a specific publication by keyword, and retrieving comments on any post. Features no-authentication access to all public Substack content, bare hostname support (e.g. example.substack.com), custom domain support, and pagination on all listing actions. Includes 5 read-only actions covering publication discovery, post content retrieval, and comment access. Ideal for content research, newsletter monitoring, and Substack data aggregation.

### LinkedIn

[linkedin](linkedin): LinkedIn integration for content sharing, post management, and authenticated user profile access. Supports text, article, image, multi-image, and reshare post creation; update and delete operations for existing posts; PUBLIC or CONNECTIONS visibility; and OpenID Connect profile retrieval (sub, name, email, picture, locale). Features OAuth2 authentication with openid, profile, email, and w_member_social scopes, LinkedIn Posts API with versioned headers (202601), and pre-encoded Rest.li post URN paths for update/delete requests. Reshare/repost actions can still be rejected by LinkedIn with 403 when the connected Developer App or member token lacks the required LinkedIn product access. Includes 6 actions covering profile retrieval, content publishing, article sharing, resharing, and post lifecycle management. Ideal for social media automation, content publishing, and user identity workflows.

### LinkedIn Community Management

[linkedin-community-management](linkedin-community-management): Dedicated LinkedIn Community Management integration for member and organization communities. Includes 24 actions for profile and page access, post lifecycle management, comments, reactions, social metadata, organization follower discovery, organization analytics, member post and follower analytics, and first-degree connection counts. Uses LinkedIn's versioned Community Management APIs with the product-specific OAuth scopes required for member and organization workflows.

### LinkedIn Ads

[linkedin-ads](linkedin-ads): Comprehensive LinkedIn Marketing API integration for managing advertising campaigns, ad accounts, creatives, and performance analytics. Supports ad account discovery (list accessible accounts, get account users and roles), full campaign lifecycle management (create, get, update, pause, activate campaigns with objectives, budgets, and targeting), campaign group organization, and creative retrieval. Features performance analytics with customizable date ranges and time granularity (daily, monthly, all), including impressions, clicks, spend, and conversions, plus optional Lead Gen form metrics (form opens, leads, qualified leads, appointments scheduled) and reach metrics (unique member reach, audience penetration, and a derived frequency) for date ranges of 92 days or less. Uses the account-scoped versioned Marketing API (v202607) — campaign, campaign-group, and creative requests are scoped to an ad account, so campaign/creative actions take an account_id. Uses OAuth2 platform authentication with r_ads, r_ads_reporting, and rw_ads scopes. Includes 11 actions covering ad account management, campaign CRUD operations, campaign groups, creatives, analytics, and user access. Ideal for advertising automation, campaign management, performance monitoring, and marketing workflow integration.

### Trello

[trello](trello): Project management integration with Trello REST API v1 for managing boards, lists, cards, and team collaboration automation. Supports full board lifecycle management (create, get, update, list boards with permission controls and filtering), list organization (create, get, update, list with positioning and archiving), complete card CRUD operations (create, get, update, delete, list cards with descriptions, due dates, member assignments, and label support), checklist management (create checklists, add checklist items with completion tracking), card attachment retrieval, and team communication (add comments with Markdown support). Features custom API Key and Token authentication, position management (top/bottom/numeric), Markdown support in descriptions and comments, member and label assignment, and comprehensive filtering options. Includes 18 actions covering members, boards, lists, cards, attachments, checklists, and comments. Ideal for workflow automation, task tracking, project organization, team collaboration, and kanban-style board management.

### Webcal

[webcal](webcal): WebCalendar integration for fetching and processing events from webcal/iCal calendar feeds. Supports retrieving upcoming events within a configurable time range, searching events by keywords across summary, description, and location fields, timezone conversion for displaying events in any timezone, and detection of recurring and all-day events. Works with any iCal-compatible calendar source including Google Calendar, Apple iCloud, Microsoft Outlook, and Airbnb. Features no authentication required (public feeds), case-insensitive search with match field identification, and comprehensive event metadata extraction (organizer, attendees, URLs). Includes 2 actions for event fetching and searching. Ideal for calendar aggregation, scheduling automation, availability monitoring, and event-based workflow triggers.

### Productboard

[productboard](productboard): Comprehensive product management integration with Productboard API v2 for managing product hierarchy entities, notes, and analytics. Supports full entity lifecycle management for features, products, components, initiatives, objectives, releases, and subfeatures with custom field support. Includes complete note/feedback operations (create, list, get, update) for simple notes and conversations with tagging, owner assignment, and customer linking. Features analytics report access, entity configuration metadata, and user information retrieval. Supports OAuth2 authentication with comprehensive scopes (product_hierarchy_data, notes, custom_fields, users, companies), cursor-based pagination, and robust error handling. Includes 12 actions covering entities, notes, analytics, and user operations. Ideal for product roadmap automation, customer feedback management, and product analytics workflows.

### ProjectWorks

[projectworks](projectworks): Professional services automation (PSA) integration with the ProjectWorks API v1 for managing projects, resourcing, timesheets, leave, invoicing, and expenses. Provides full read and write access to core entities — users, clients, projects, modules, tasks, resourcing bookings, timesheets, leave requests, invoices, expense claims, and offices — with list/get reads and create/update/delete writes. Updates to clients, projects, modules, tasks, and users are partial (PATCH), while leave and expense-claim updates are full replacements (PUT). Includes sub-resource management for project/task user rates, task placeholders, user roles, leave balances, employment postings, and custom fields, plus receipt attachment (base64 or URL download) on expense claims. Features HTTP Basic authentication via an API account (Consumer Key/Secret), pagination on all list actions (`page`/`page_size`), and `modified_since_date` filtering for incremental syncing. Ideal for PSA automation, resource planning, time tracking, and finance reporting workflows.

### Netlify

[netlify](netlify): Web hosting and deployment integration with Netlify API v1 for managing sites and deployments. Supports complete site lifecycle management (create, list, get, update, delete sites with custom domain configuration), deployment operations (list deploys, create deploys with file uploads using SHA1 deduplication, get deploy details), and hosting automation. Features OAuth 2.0 platform authentication, automatic file hashing for efficient deployments, and comprehensive error handling. Includes 8 actions covering site management and deployment workflows. Ideal for static site hosting, continuous deployment automation, and web hosting management.

### Typeform

[typeform](typeform): Form building and data collection integration with Typeform API for managing forms, responses, workspaces, themes, images, and webhooks. Supports complete form lifecycle management (list, get, create, update, delete forms with fields, settings, and logic), response retrieval with filtering by date and completion status, workspace organization (list, get, create, update, delete), theme customization (list, get, create, delete with colors and fonts), image management, and webhook configuration for real-time notifications. Features OAuth 2.0 platform authentication with comprehensive scopes (accounts, forms, responses, workspaces, themes, images, webhooks read/write, offline for refresh tokens), pagination support, and 24+ field types including text, multiple choice, rating, file upload, and payment. Includes 24 actions covering user info, forms, responses, workspaces, themes, images, and webhooks. Ideal for survey automation, lead generation, customer feedback collection, and form workflow integration.
### Teams

[teams](teams): Microsoft Teams integration for channel and messaging workflows. Supports listing and searching channels, sending messages with agent attribution, reading recent channel messages, fetching message thread replies, and replying to existing threads. Features Autohive platform Teams authentication (Bot Framework + Graph API). Includes 7 actions: list_channels, search_channels, get_channel_by_name, send_message, get_channel_messages, get_message_replies, and reply_to_message. Ideal for team notification automation, message monitoring, and conversational workflow integration.

### GitHub

[github](github): Comprehensive GitHub integration for complete repository management via GitHub REST API v2022-11-28. Supports repository CRUD (create, get, list, update, delete), branch management (list, get, create, delete, branch protection rules), commit history and diffs (list commits, get commit details, compare branches), issue tracking (list, get, create, update issues with labels and assignees, comments), pull request workflows (list, get, create, merge PRs, reviewer management, PR reviews), GitHub Actions (list workflows, get workflow runs), file operations (get, create, update, delete files with base64 encoding), webhooks (create, list, delete), gists, user and organization management, releases (list, get, get latest, get by tag), and tags. Features OAuth 2.0 platform authentication with repo, read:org, gist, admin:repo_hook, and workflow scopes, automatic pagination, and comprehensive error handling. Includes 47 actions across repositories, branches, commits, issues, pull requests, workflows, files, webhooks, gists, users, organizations, tags, and releases. Ideal for DevOps automation, code review workflows, CI/CD integration, and repository management.

### GitLab

[gitlab](gitlab): Read-only GitLab integration for DevOps monitoring via GitLab REST API v4. Supports project browsing (list, get projects with statistics), issue tracking (list with filtering by state/labels/milestone/assignee, get issue details), merge request review (list, get, view changes/diffs, list commits in MRs), branch inspection (list, get branch details with protection status), commit history (list commits with date/path/author filtering, get commit details with stats, view commit diffs), CI/CD pipeline monitoring (list pipelines with status filtering, get pipeline details, list pipeline jobs), repository access (list directory tree recursively, get file contents as base64 or raw text, compare branches), and container registry access (list repositories, get repository details, list and get image tags). Features OAuth 2.0 platform authentication with read_api, read_user, read_repository, read_registry, and related scopes, automatic project ID encoding for path-based identifiers, pagination support (up to 100 per page), and comprehensive error handling. Includes 25 read-only actions covering user info, projects, issues, merge requests, branches, commits, pipelines, repository, and container registry. Ideal for DevOps monitoring, code review workflows, CI/CD status tracking, and GitLab data access.

### Unleashed

[unleashed](unleashed): Unleashed inventory and sales workflows with 39 actions for products, stock, pricing, customers, sales orders and lines, shipments, invoices, quotes and reference data. Uses custom API ID/Key authentication with signed requests, connected-company identification and independent write verification.

### X (formerly Twitter)

[X](x): X (formerly Twitter) integration for social media automation via X API v2. Supports post lifecycle management (create, get, delete, search posts with advanced query operators), combined post-with-media action for streamlined content publishing with images, GIFs, and videos, bookmark management (get, add, remove bookmarks), repost operations, follow/unfollow users, and user profile retrieval. Features connected account support for automatic user info retrieval and pagination support for large datasets. Uses OAuth 2.0 with PKCE authentication. Includes 15 actions covering posts, bookmarks, reposts, and user operations. Ideal for social media automation, content scheduling, brand monitoring, content curation, and community management workflows.

### NZ Post

[nz-post](nz-post): Search New Zealand addresses, check address matches, retrieve ParcelAddress and postal details, and search partial addresses. Includes 5 lookup actions using ParcelAddress and NZPost.AddressChecker with Autohive's shared application credentials and automatic token renewal. Users do not need a NZ Post account or connection. Deployment requires approved access to both APIs and approval for the intended use. Rates and label creation are outside this release.

### NZBN (New Zealand Business Number)

[nzbn](nzbn): Integration with the New Zealand Business Number (NZBN) API for searching and retrieving business entity information from the NZBN Register. Supports searching entities by name, trading name, or NZBN with filters for entity type and status, retrieving detailed entity information, accessing addresses, roles/officers, trading names, GST numbers, and industry classifications (ANZSIC codes), and tracking entity changes over time. Features token-optimized entity summary action with 99% LLM token savings (returns only NZBN, entity name, and registered office), 2-legged OAuth (Client Credentials) authentication with automatic token caching and refresh, zero-config experience for end users with server-side credential injection, sandbox and production environment support, and comprehensive error handling. Includes 10 actions covering entity search, full and summarized details retrieval, and change tracking. Ideal for business verification, due diligence, compliance workflows, and NZ company data integration.

### LINZ (Land Information New Zealand)

[linz](linz): Integration with the LINZ Data Service (LDS) WFS API for reading New Zealand property, title, ownership and parcel data. Supports searching property titles (including owners) by owner name, title number, land district or status, looking up the owners of a single title, finding owner names that appear on more than one property title within a scoping filter (a name match rather than verified common ownership — LINZ exposes no cross-title owner identifier, so results are candidates for verification), searching primary parcels by appellation/title/intent/district, listing the layers an API key can query (doubling as a connection diagnostic), and running raw WFS queries against any LDS layer or table via CQL filters. Uses a per-user LINZ Data Service API key (custom auth); ownership data (layer-50805) additionally requires the account to accept the LINZ Licence for Personal Data. Includes 6 actions. Note: LINZ data does not classify properties as commercial vs residential — that lives in council/QV rating data. Ideal for property research, ownership research, and NZ land data workflows.

### New Zealand Legislation

[nz-legislation](nz-legislation): Read-only access to the Parliamentary Counsel Office's New Zealand Legislation Data API. Supports title and full-content search with legislation-specific filters, paginating through a work's complete version history, retrieving canonical version metadata and HTML/PDF/XML format links, searching official XML provisions, and retrieving provisions by exact section label or source provision ID. Uses a per-user or organisation API key in the `X-Api-Key` header for both API and XML requests, exposes daily quota state for API responses, and handles the separate five-minute IP burst limit. Includes 5 actions. Ideal for legal research, legislative monitoring, historical-version analysis, and workflows that need structured New Zealand law source data. API content is not legal advice.

### Stats NZ Datafinder

[stats-nz-datafinder](stats-nz-datafinder): Read-only access to Stats NZ Geographic Data Service layers through Datafinder’s Koordinates API and WFS services. Supports scoped queries by WGS84 polygon, point, bbox, Polygon/MultiPolygon GeoJSON file, or attribute filter, returning compact attribute records (geometry omitted unless requested) with area-weighted overlap for polygon clips. Query Layer can export retrieved features as a platform GeoJSON file. Query Area Statistics returns compact area-weighted additive Census totals for a catchment polygon (inline or from a GeoJSON file) without dumping raw SA1 records. Also returns citation-ready layer metadata (vintage, licence, attribution, codebook field titles) and public vector-layer discovery. Uses a Datafinder API key. Includes 4 actions. Ideal for catchment, census, and other NZ geographic analysis workflows.

### Code Analysis

[code-analysis](code-analysis): Python code execution integration for data analysis, file processing, and automation tasks. Supports executing arbitrary Python code in a sandboxed environment, processing input files (CSV, Excel, JSON, images, PDFs), and automatically detecting and returning generated output files with base64 encoding. Pre-installed libraries include numpy, Pillow, PyPDF2, python-docx, reportlab, openpyxl, XlsxWriter, matplotlib, and python-pptx. Features ActionResult return type for cost tracking. No authentication required. Includes 1 action. Ideal for data transformation, document generation, chart creation, and custom automation workflows.

### Shopify Customer

[shopify-customer](shopify-customer): Facilitates customer self-service through the Shopify Customer Account API. Supports authenticated customer operations, including viewing and updating profiles, managing address books (list, create, update, delete, set default), and accessing order history. Features OAuth 2.0 with PKCE authentication helpers.

### SQL Database

[sql-database](sql-database): Query and update Microsoft SQL Server (including Azure SQL), PostgreSQL and MySQL/MariaDB databases using a connection string. Provides a read-only `query` action with layered SQL validation and database transaction protections, and an `execute` action for INSERT, UPDATE, DELETE and MERGE with RETURNING/OUTPUT support. Includes parameter binding, row limits, timeouts, TLS options and a WHERE-clause guard. Uses custom authentication with a database type and masked connection string. Use a database login restricted to reading for connections that must never write data. Ideal for reporting, data lookups and operational record updates.

### Supabase

[supabase](supabase): Backend-as-a-Service integration with Supabase for database operations, storage management, and user authentication administration. Supports full database CRUD operations via PostgREST (select with filtering/ordering/pagination, insert with upsert support, update, delete), PostgreSQL function calls (RPC), storage bucket management (list, get, create, delete buckets), file operations (list files, delete files, get public URLs), and auth user administration (list, get, delete users). Features custom API key authentication with Project URL and Service Role Secret, PostgREST filter operators (eq, neq, gt, gte, lt, lte, like, ilike, is, in), pagination support with Range headers, and comprehensive error handling. Includes 15 actions covering database operations, storage management, and auth administration. Ideal for backend automation, data management, file storage workflows, and user administration.
### AWS Security

[aws](aws): Comprehensive AWS security monitoring integration for Security Hub, GuardDuty, Inspector, CloudWatch, and CloudTrail. Supports Security Hub findings management (list, get details, update workflow status with notes, get security insights with enriched results), GuardDuty threat detection (list detectors, list and filter findings, get finding details, archive findings), Amazon Inspector vulnerability findings queried directly (not via Security Hub's forwarded copy, avoiding sync lag), with an ACTIVE-status default and a last_hours shortcut for newly-discovered findings, plus batched finding-detail lookups, CloudWatch metrics and alarms (list metrics, get metric data with time ranges, describe alarms by state/name/prefix, get alarm history with filtering, set alarm state for testing), CloudWatch Logs (describe log groups, filter log events with pattern matching, get log events from specific streams), and CloudTrail audit logging (lookup events by attribute with date filtering, describe trails, get trail status, get event selectors). Features custom authentication with AWS access key, secret key, optional session token (for STS temporary credentials), and region configuration, async boto3 execution via thread pool executor, robust serialization for datetime/Decimal/bytes types, AWS-specific error code extraction, and parallel insight result fetching with asyncio.gather. Includes 22 actions across 6 AWS services covering security posture assessment, vulnerability management, threat detection, infrastructure monitoring, log analysis, and audit trail investigation. Ideal for security operations, compliance monitoring, incident response, and cloud infrastructure observability workflows.
### Jira

[jira](jira): Jira Cloud integration for project and issue management via the Jira REST API v3 and Agile API v1. Supports full issue lifecycle management (create, read, update, delete, bulk create, search with JQL), workflow transitions, comments, worklogs, issue links, and watchers. Covers project management (projects, components, versions, roles), sprint planning (boards, sprints, backlog, move issues), user operations (search, get, current user, assign), and metadata lookup (fields, priorities, issue types, status categories). Also includes dashboard management (list, search, get gadgets). Features OAuth 2.0 authentication with automatic Atlassian Cloud ID discovery, Atlassian Document Format (ADF) conversion for all text fields, and exact datetime formatting for worklogs. Supports pinning to a specific Jira site via the JIRA_CLOUD_ID environment variable for multi-site accounts. Comprises 45 actions covering issues, comments, projects, users, boards, sprints, worklogs, links, watchers, dashboards, and field metadata. Ideal for project management automation, sprint planning workflows, issue triage, time tracking, and Jira data reporting.

### JobAdder

[jobadder](jobadder): Recruitment management integration for JobAdder's v2 API. Supports connected-user discovery; search and retrieval across jobs, candidates, contacts, companies, applications, and placements; candidate creation and submission to jobs; and related records including notes, activities, attachments, skills, availability, addresses, and timesheets. Includes full-text note filtering and note-type discovery, plus candidate attachment category discovery, download, upload, and metadata updates. Features OAuth 2.0 platform authentication with least-privilege scopes, tenant-specific API URL validation, pagination, date and status filters, duplicate-candidate override support, and bounded 5 MiB attachment transfers. Includes 59 actions spanning recruitment, CRM reporting, document management, and placement workflows.

### Companies Register

[companies-register](companies-register): Integration with the New Zealand Companies Register API v2 (MBIE) for managing registered NZ companies. Supports retrieving full company details and ETag snapshots, listing and updating company contacts (addresses, phone, email) with concurrency control via If-Match headers, adding new contacts for pre-incorporated companies, searching the NZ Post address file for valid delivery point identifiers, and filing annual returns with direct debit or credit card payment. Implements the UUID vs NZBN lifecycle rule — UUID for pre-incorporated companies, NZBN for registered companies (status 50). Address updates require a future effectiveDate (minimum 5 working days for Registered Office and Address for Service). Annual return declaration must be the exact certified statement string. Features dual authentication via Azure API Management subscription key and RealMe OAuth 2.0. Comprises 6 actions covering company details, contacts, address search, and annual return filing. Ideal for NZ business compliance automation, company maintenance workflows, and annual return management.

### YouTube

[youtube](youtube): YouTube Data API v3 integration for managing videos, channels, playlists, and comments. Supports video search and retrieval, channel information, playlist management, and comment operations. Features OAuth2 authentication with YouTube scopes. Ideal for content automation, analytics, and video workflow management.
### Trade Me for Sellers

[trademe](trademe): Read account details, seller listings, residential property sale and rental listings, and commercial property sale listings with Trade Me OAuth 1.0a custom authentication. Includes ten read-only actions with seller filters, property details, and location lookups. Deployed actions use production. Live tests and the local authorization tool use sandbox.

### Trade Me Jobs

[trademe-jobs](trademe-jobs): Employer company setup, position reads, job catalogue lookups and validation-only requests with bring-your-own OAuth 1.0a custom authentication. Nine actions; position validation always uses dry-run mode. Uses production for customer connections; live tests are pinned to sandbox. Does not save or publish job ads.

### Toggl Track

[toggl](toggl): Time tracking integration with Toggl Track API for managing time entries and workspace data. Supports creating time entries with start/stop times, descriptions, project assignments, billable flags, and tags. Features API token authentication via HTTP Basic Auth. Ideal for automating time tracking workflows and logging billable hours.

### Karakeep

[karakeep](karakeep): [Karakeep](https://karakeep.app) integration for saving bookmarks and managing tags on Karakeep Cloud or a self-hosted instance. Supports creating bookmarks of type link, text, or asset (duplicate URLs return the existing bookmark with `already_existed`), attaching tags by name or id, creating and listing tags, listing bookmarks (including by tag), search (full-text, semantic, or hybrid), and fetching a bookmark by id. Custom authentication with an HTTPS instance URL (for example `https://cloud.karakeep.app`; `http://` is rejected) and an API key from the Karakeep app. Includes 8 actions.

### Metabase

[metabase](metabase): [Metabase](https://www.metabase.com) integration for exploring data and building analytics content on Metabase Cloud or a self-hosted instance (0.49+). Lists databases and tables (filtered by schema or name) with field types and foreign keys, searches and browses questions, models, dashboards and collections, runs SQL or saved questions (with filter values) and returns rows keyed by column name (up to 2,000 rows), saves SQL as questions, and creates collections and dashboards and adds questions to them without disturbing existing cards. Custom authentication with an HTTPS instance URL (sub-paths allowed) and a Metabase API key; the key's group permissions decide what the agent can see. Includes 15 actions.

### Windcave

[windcave](windcave): Read-only integration with the Windcave REST API for retrieving transactions and payment sessions by ID. Includes 2 actions: `get_transaction` returns authorisation status, settlement date, surcharge, and the full card-redacted transaction record for reconciliation workflows; `get_session` returns session details and payment attempts with every card object recursively redacted. Transactions and sessions must already exist in the merchant's Windcave account, and the integration never creates, captures, refunds, or voids payments. Uses HTTP Basic Authentication with a Windcave REST API username and key. Targets the Windcave production endpoint and requires production credentials; UAT credentials are not supported. Ideal for payment reconciliation and status lookups in New Zealand, Australia, and the Pacific.

### OpenRouteService

[openrouteservice](openrouteservice): Geocode addresses, create exact drive-time isochrone GeoJSON polygons, and calculate labelled road-network travel-time matrices through OpenRouteService. Uses an API-key connection, defaults address searches to New Zealand, flags low-confidence matches for human confirmation, and returns rate-limit retry guidance for spatial catchment workflows.

### WorkflowMAX

[workflowmax](workflowmax): Manage clients, jobs, job notes and timesheets using WorkflowMAX API v2. Retrieve staff, tasks, quotes, invoices, suppliers and purchase orders with explicit pagination. Uses the existing `WorkflowMax` platform OAuth provider.

### WorkZappy

Manage WorkZappy projects, tasks, and comments from Autohive workflows. Look up members, task types, phases, and tags to route meeting follow-ups. Connect with a personal API Client ID and Secret Key. [WorkZappy setup and usage](workzappy/README.md)

## Template

Use the [released SDK starter template](https://github.com/autohive-ai/integrations-sdk/tree/release/2.1.0/samples/template) for new integrations. Omit its standalone `pytest.ini` when copying it here so tests inherit this repository's shared fixtures and configuration.

New integrations and explicit SDK 2 upgrades should use `autohive-integrations-sdk~=2.1.0`. An explicitly scoped SDK 3 migration uses `autohive-integrations-sdk~=3.0.0rc1`, which also accepts final 3.0.x releases; see the [SDK 3 files guide](https://github.com/autohive-ai/integrations-sdk/blob/3.0.0rc1/docs/manual/files.md). Existing integrations retain their own pins and behavior; updating this documentation does not upgrade them. SDK `master` tracks 3.x development, not the released 2.1.0 contract. Use the [canonical SDK skills](https://github.com/autohive-ai/integrations-sdk/tree/release/2.1.0/skills) for building, testing, reviewing, migrating, and upgrading integrations, and [CONTRIBUTING.md](CONTRIBUTING.md) for this repository's installed Python HiveUp workflow.

## Testing

See [CONTRIBUTING.md](CONTRIBUTING.md) for instructions on running and writing unit tests.

### Lusha

[lusha](lusha): Find and enrich business contacts and companies using Lusha v3. Includes 12 actions for identifier-based lookup, batch enrichment, filtered prospecting with explicit pagination, filter discovery, account credit usage, and asynchronous contact enrichment job status. Uses custom API-key authentication and preserves provider credit usage and per-record errors.
