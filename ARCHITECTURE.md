# Twiggy Genie architecture

[Overview](README.md) · [Tool contract](API.md) · [User guide](GUIDE.md)

## How an order reaches the database

```mermaid
flowchart TD
    UI["React web app"] -->|Chat| A["FastAPI dialogue policy"]
    UI -->|Cart and menu| H["Authenticated JSON routes"]
    Client["External MCP client"] -->|Bearer token| M["Streamable HTTP /mcp"]
    A -->|Optional interpretation| G["Groq"]
    A -->|Read-only lookup| W["Wikipedia, weather, news"]
    A -->|In-process tool call| Registry["FastMCP tools"]
    H --> Registry
    M --> Registry
    Registry --> C["Commerce validation"]
    C --> D["In-memory catalogue"]
    C --> DB["PostgreSQL or SQLite"]
    DB -->|Order snapshots| S["Status simulator and SSE"]
    S --> UI
```

The deployment runs the browser assets, API, agent and MCP transport in the same FastAPI project. This keeps one tool implementation for web and remote callers. The browser never needs a model API key. External clients bring their own dialogue policy.

## Checkout state machine

```mermaid
stateDiagram-v2
    [*] --> Cart
    Cart --> Review: preview_order
    Review --> Cart: edit or expiry
    Review --> Placed: approved and total at most INR 2000
    Review --> SecondReview: approved and total above INR 2000
    SecondReview --> Cart: edit or expiry
    SecondReview --> Placed: new ID approved
    Placed --> Accepted
    Accepted --> Preparing
    Preparing --> OutForDelivery
    OutForDelivery --> Delivered
    Placed --> Cancelled
    Accepted --> Cancelled
```

Preview and second review are temporary account state. A durable order first exists at PLACED. The simulator derives status from timestamps. The displayed states correspond to PLACED at 0 seconds, ACCEPTED at 30, PREPARING at 60, OUT_FOR_DELIVERY at 90 and DELIVERED at 120.

## Storage and ownership

| Table | Owner or key | How the app uses it |
|---|---|---|
| users | Account ID | Profile, cart quantities by dish ID, latest preview and dialogue state |
| tokens | Token digest → user | Browser and bearer credentials with expiry |
| orders | Order ID → user | Receipt snapshot, creation time and optional cancellation time |
| rooms | Room ID → host | Member contributions, names and votes |
| taste_profiles | User ID | Favourites, spice preference and history cutoff |
| restaurants, dishes | Dataset IDs | Seeded SQL records. Runtime searches use in-memory catalogue indexes. |
| model_budget | Provider key | Shared model usage counters and cooldown |
| request_windows | Hashed scope and identity | Minute buckets and request counts |

The runtime catalogue comes from `data/restaurants.csv` and `data/dishes.json`. Changing SQL catalogue rows alone will not change search results. Refresh the source files, reconcile the seeded tables and restart workers together when replacing the dataset.

## Request boundaries

The browser sends authenticated JSON to FastAPI. The chat endpoint streams newline-delimited tool names, response fragments and a final result. The Python agent calls the official FastMCP registry in process through call_tool. A remote assistant calls the same tools over stateless Streamable HTTP at /mcp. The commerce endpoints at /api/tools/{name} expose the same implementations. The SDK smoke test uses an actual HTTP session.

- app.py handles Argon2 login, opaque seven-day bearer sessions, profile, weather, group invitations, SSE and static files. Tokens are hashed at rest. Guest and evaluator sessions are disposable.
- commerce.py loads the read-only catalogue by original ID and seeds SQL tables. Restaurant descriptions are excluded before indexing, persistence and model access. Profile and active cart JSON share a user row. Each order stores its own immutable receipt. Room contributions are snapshots. Schema creation is for new installations only.
- tools_api.py defines typed tools. Identity comes from authenticated request context. Tools never accept a user ID. SQLite uses BEGIN IMMEDIATE for this demo. PostgreSQL uses SELECT FOR UPDATE on the owner, serializing mutations and checkout. Separate tabs share one cart and one dialogue per account.
- agent.py parses constraints and conversational edits. With a Groq key it can classify a message with a typed interpret_request function for broader prompts. Local commands handle approvals and numeric operations. The model does not receive account credentials or restaurant descriptions. A database row serializes model reservations across workers. Classification and general replies have separate 320 and 450 completion token caps and HTTP timeouts. The server validates search arguments. Only the local policy can edit a cart or request placement. User memory stores filters, candidate IDs, pending edits and the latest approval reference. Checkout validates that reference independently.
- ui.tsx owns the responsive views. brass.tsx draws a Three.js spice orbit with pointer interaction. Food and character are illustrations with clickable dish areas. Voice depends on browser recognition and synthesis. Weather uses Open-Meteo, rounded coordinates and a time-based fallback.

## Rules

Search filters the delivery city, restaurant rating, cuisine, menu price, spice, ETA, diet and allergens. Stored coordinates override a city centroid calculated from restaurants. Street text alone is not geocoded. ETA is preparation plus rounded-up Haversine distance at 24 km/h. Multiple dishes use the slowest ETA, zero fees and one simulated aggregate order, even across venues. is_open is authoritative. The catalogue cannot guarantee kitchen cross-contact safety.

Preview creates a single-use random ID tied to the owner's current cart snapshot, total and five-minute expiry. Cart and profile edits invalidate it. Checkout repeats validation in the transaction. Above ₹2,000 the first approval rotates the ID for a second prompt. A hard profile cap still applies. Genie waits for a separate explicit yes. An external client must collect human approval itself before sending the ID. Possession of an ID alone cannot prove a human clicked. No payments or food deliveries occur.

Status is derived from elapsed time in 30-second steps. SSE reconnects every 50 seconds. Cancellation is accepted only in the first two states. No background scheduler is required.

## Exposure and limits

Use TLS, a strict ALLOWED_HOSTS list, external rate limits for anonymous sessions, login and chat, and a managed database. Do not put real credentials or personal addresses in demo data. Room links are bearer invitations, including read access to shared names and items. Only the host imports the snapshot and reviews the order. A vote indicates readiness, not authority. The database shares auth request counters across instances. There is no payment splitting, expiring invite UI, account recovery or automated retention job yet.

## Shared meals and personalisation

Group links disclose shared names, dishes, prices, readiness and host city to link holders. The host imports a snapshot with its revision. Changes invalidate an old revision. Import checks contributors' individual picks against their current profiles and the combined cart against the host profile. It replaces the host cart and clears prior approvals. Links do not expire automatically.

Genie ranks dish IDs by appearances across the last 30 non-cancelled orders, newest first on ties. It checks up to three candidates through search_restaurants against the current filters. The “repeat” shortcut considers only the last order. Neither shortcut places an order.


## Web and MCP boundaries

Browser requests use a custom same-origin header and an HttpOnly cookie scoped to /api. The server checks Origin and Fetch Metadata when supplied. The MCP endpoint accepts bearer authentication only. The one-time browser migration exchanges the former stored bearer for a separate cookie and invalidates the old token. Token export requires a browser session.

The startup response combines health, profile and bag. WebP images replace the three large PNG references. Each order stream computes simulator transitions from cached receipts every two seconds. A lightweight database query checks for new orders or cancellations every four seconds, so the full history is read only at connection time and on changes.

## Budget plans

The planner searches the eligible catalogue before applying taste filters to savoury portions. It reserves the cheapest eligible shared dessert if requested. Among variants with the same base dish name it keeps the cheapest, breaking ties by rating and then ETA. For a fixed number of distinct dishes, the least expensive combination takes each of the cheapest distinct names once and repeats the cheapest dish for the remaining people. It adds variety while those substitutions fit the budget. Sorting dominates at O(n log n) for n eligible listings.

The server stores the plan ID, original bag, chosen quantities, expiry and cap in the authenticated user's memory. Adding a plan checks the ID, expiry, bag snapshot, prices, profile and restaurant availability inside one cart transaction. The browser passes the ID it displayed to guard against a different plan in a second tab. Replacing the plan or editing the profile invalidates it. The plan ID cannot authorize a purchase.

Recommendation explanations use structured tool data and the active spending and time limits. The client computes Craving DNA from the signed-in user's order snapshots, ignoring cancelled orders and counting repeated portions. The restaurant cuisine comes from catalogue metadata. Sweet dishes use a fixed list of dessert names because there is no sweetness field.

### Intent routing

Common Hinglish phrases work locally. Ambiguous requests can use one model call to suggest a search, refinement, alternative, question, live information request or clarification. The classifier has no commerce capabilities. The chat policy handles informational turns separately and invalidates stale approvals. For search, the MCP server applies meal_style to eligible dish names before ranking and pagination. Only the profile and explicit filters control dietary safety. Meal styles do not establish nutrition facts.

### Conversation and public information

The agent handles help and questions before cart operations. An informational turn revokes stale checkout approval. conversation.py uses a separate text-only completion with no tools and shares the database-backed model quota. It receives the question, one bounded previous informational turn if recent, language hint and optionally retrieved snippets. The account memory stores that turn until replaced or cleared. A 15-minute read window limits reuse. Ambiguous queries can consume both a classification call and a reply call.

online.py confines requests to fixed HTTPS endpoints. Wikipedia search keys are escaped. Headlines use Google News article links. Weather uses city-level coordinates. Responses can be cached for five minutes per worker with a 128-entry cap. Links come from the lookup code, never generated text. The browser renders text and links separately. Retrieved content is untrusted and cannot invoke commerce tools. Model summaries can still be incorrect. Open the cited pages to check.

### Taste memory and similarity ranking

The taste_profiles table is created at startup with an owner foreign key as its primary key. GET and POST /api/taste derive the account from the authenticated session. Writes accept only named operations, catalogue favourites or known dish topics, and four spice settings. Clearing writes a timestamp cutoff. Orders remain in the ledger. Cancelled orders stop contributing to recommendations at the next lookup.

After the normal eligibility checks, taste.py computes sparse unit vectors from dish-name words and hand-labelled food concepts. A favourite contributes six votes. Each distinct dish family in an eligible historical order contributes one. The weighted sum is normalized for cosine scoring. Preferred spice is a soft adjustment. Explicit similarity searches weight the closest reference match four times, omit the reference family and require a shared feature. Cheapest-first sorting takes precedence when requested. Menu constraints are preserved on fallback. This is a content-based recommender with a fixed vocabulary. It neither trains a language model nor sends purchase history to an embedding service.

### Voice interface

voice.ts uses the browser speech recognition and synthesis interfaces. Interim recognition appears in a read-only input. On completion only final segments are kept as an editable draft. A failed session restores the original draft. The microphone cannot submit form data. Playback selects a voice by script and locale, expands prices and duration units, and reads long replies in chunks. Starting dictation cancels playback. No audio files or additional provider keys are required by the app.

conversation.py maps exact regional commands, local digits and common Hindi budget phrases into the same dialogue policy as typed input. Question-mark approvals request clarification. Selection, quantity changes and review use existing server-side tools and the same approval policy.


## Search performance and validation

The immutable catalogue is grouped by city at startup. Each search computes travel time once per eligible restaurant for the current delivery coordinates. Prep time remains specific to each dish. No personalized result is shared between accounts. A regression compares every open-city result with the independent per-item ETA calculation at default and custom coordinates.

Explicit MCP exclusions are normalized and checked against the tracked set. A generic nut exclusion covers peanut and tree nut. Unsupported structured exclusions return an error. Chat recognizes a limited vocabulary and cannot establish kitchen safety or cross-contact. Diet and allergens belong in the profile. Validation errors omit the raw input. Tool events and text fragments are streamed separately. The provider response is assembled before text chunks are emitted.

## Design trade-offs

| Decision | Benefit | Cost or boundary |
|---|---|---|
| Web agent calls the FastMCP registry in process | The web app and remote clients share validators without an HTTP round trip inside the service. | Local tests alone cannot verify the remote transport. The SDK suite connects over HTTP. |
| In-memory catalogue plus SQL user state | City indexes and per-search travel times keep reads inexpensive. | Catalogue changes require source refresh and worker restart. Live stock is outside the simulator. |
| One cart and one active preview per account | A transaction can invalidate older approvals and serialize concurrent checkout. | Two tabs share state. After an edit the user must review again. |
| Deterministic rules with optional LLM hints | Core ordering works during provider outages and numeric limits stay under server control. | Unfamiliar language may need clarification. General conversation depends on the model quota. |
| Time-derived order status and SSE | Simulated tracking needs no queue worker. | It models elapsed time only. Clients must reconnect and real courier telemetry is unavailable. |
| Local taste vectors | Ranking needs no external embedding service or purchase-history upload. | Similarity is limited to known dish names and curated features. |
