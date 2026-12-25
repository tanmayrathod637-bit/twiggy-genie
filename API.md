# Twiggy API and MCP reference

[Project](README.md) · [Architecture](ARCHITECTURE.md) · [OpenAPI explorer](https://twiggy-genie-phi-livid.vercel.app/docs)

## Connect an assistant

Use Streamable HTTP at `https://twiggy-genie-phi-livid.vercel.app/mcp`. For local testing use `http://127.0.0.1:8000/mcp`. Each call runs as the bearer token's owner. The normal app also exposes these tools through JSON routes.

1. Create an isolated evaluation account. Each request to this endpoint creates a new account, so keep the same token throughout one scenario.
2. In MCP Inspector select Streamable HTTP, paste the endpoint and set `Authorization` to `Bearer <token>`. If the client has a dedicated bearer-token box, paste just the token there.
3. Connect, initialize and list tools. The server advertises 11 input and output schemas. Start with `search_restaurants`. Never put a token in a URL, log, screenshot or repository.

### Create a test account

Run in a POSIX shell with Python and curl installed. The commands store the token in the current shell and print only search results.

~~~sh
BASE_URL=http://127.0.0.1:8000
TOKEN=$(curl -fsS "$BASE_URL/api/eval/token" \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}' \
  | python -c 'import json,sys;print(json.load(sys.stdin)["token"])')

curl -fsS "$BASE_URL/api/tools/search_restaurants" \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"max_price":299,"min_spice":4,"max_eta":45,"limit":3}'
~~~

`POST /api/eval/token` returns `{"token":"<opaque token>"}`. The example uses HTTP JSON for a quick check. Run [smoke.py](smoke.py) against a disposable local server to exercise the MCP protocol with the official SDK.

### Profile fields

| Field | Accepted values and meaning |
|---|---|
| city | Bengaluru, Chennai, Delhi, Hyderabad, Mumbai or Pune |
| diet | `veg`, `jain`, `eggetarian` or `nonveg` |
| allergens | Array of `peanut`, `tree_nut`, `egg`, `shellfish`, `gluten`, `dairy`, `soy`. The alias `nuts` covers peanut and tree nut. |
| budget | Integer ₹1–₹100,000. Defaults to ₹500 for the entire cart. |
| address | Optional text up to 300 characters |
| lat, lng | Supply both coordinates or neither. The default is the city's restaurant centroid. |

## Tool contract

Use `tools/list` for exact schemas. The examples below are tool arguments. Replace identifiers with values returned in your own session. Search and menu results contain `items` and `restaurants`. A cart receipt includes quantities, total, budget and ETA. Prices are whole INR and times are minutes unless marked otherwise.

| Tool | Example arguments | Result or effect |
|---|---|---|
| `search_restaurants` | `{"max_price":299,"max_eta":45,"min_spice":4}` | Eligible dishes, number of matches and venues |
| `get_menu` | `{"restaurant_id":"R001"}` | Venue and eligible dishes. A closed venue has no available items. |
| `add_to_cart` | `{"dish_id":"D0001","quantity":1}` | Adds 1–100 portions subject to the resulting line and cart limits |
| `edit_cart` | `{"dish_id":"D0001","quantity":0}` | Sets a quantity, removes at zero or swaps with optional `replacement_id` |
| `view_cart` | `{}` | Recalculates the cart receipt |
| `preview_order` | `{}` | Receipt, `confirmation_id`, `expires_at` in Unix seconds and approval flags |
| `place_order` | `{"confirmation_id":"<current ID>"}` | Either a second approval challenge or a receipt with `order_id` and status |
| `track_order` | `{"order_id":"<order ID>"}` | Owner's receipt with current status |
| `cancel_order` | `{"order_id":"<order ID>"}` | Cancels only while PLACED or ACCEPTED |
| `optimize_budget` | `{"people":3,"budget":500,"dessert":true}` | Tries to fit 1–12 people and the existing bag. A feasible plan includes `plan_id`. |
| `add_budget_plan` | `{"plan_id":"<plan ID>"}` | Rechecks and adds an unexpired plan. Checkout still needs a preview. |

### Search filters

- `query` matches dish name, venue name or cuisine. `cuisine` narrows venue cuisine. `city` must match the account. `min_rating` uses restaurant rating.
- `veg_only`, `jain` and `exclude` add restrictions. A search cannot relax the profile. `max_price` is inclusive per dish. Check the quantity and existing bag before offering an order.
- `min_spice`, `max_spice`, `max_eta`, `cheapest_first` and `limit` control filtering and ranking. The default limit is 20 and the valid range is 1–100.
- `personalized` uses saved tastes and eligible history. `similar_to` requests related dishes. `crunchy` and `meal_style` use dish-name heuristics. Styles are `light`, `homestyle`, `protein` and `filling`. No nutrition measurement is implied.

## Approval protocol

1. Display the latest preview, including quantities, amount and ETA. Wait for a separate affirmative response.
2. Send its ID to `place_order` within five minutes. For totals above ₹2,000 the first approval returns a new ID. Show that challenge and wait for a second approval.
3. Treat only a response with an `order_id` as a placed order. Discard consumed IDs. A cart or profile edit requires a new preview. After a network interruption check order history before trying again.

A third-party assistant must obtain the human's consent. The server verifies account ownership, freshness, amount and cart state. It cannot independently observe what the assistant showed the user.

## HTTP routes

Unless marked public, use a bearer token or the web app's authenticated session. The browser sends `X-Twiggy-Web: 1` with its HttpOnly cookie. MCP accepts bearer authentication only.

| Method and route | Use |
|---|---|
| GET /api/health | Public. Returns readiness, city list, storage and agent mode |
| POST /api/eval/token | Public. Creates a test profile and seven-day bearer token |
| POST /api/auth/signup, /api/auth/login | Public. Send email and password. Signup can include a profile. |
| POST /api/auth/logout | Ends the current session or bearer token |
| POST /api/web/session | Web header required. Starts or resumes the guest or signed-in session |
| POST /api/web/mcp-token | Requires the browser cookie and web header. Issues a separate seven-day token. |
| GET, PATCH /api/profile | Read or update preferences. Updates invalidate approvals and reconcile cart contents. |
| GET, POST /api/taste | Read preferences or send actions `save`, `remove`, `spice`, `clear` with a known name or spice |
| POST /api/tools/{name} | JSON arguments for one registered tool |
| POST /api/chat | Send `{"text":"dosa under 300"}`. Read newline-delimited JSON with tool events, text fragments and a final result. |
| GET /api/orders, /api/events | Order history as JSON or status updates over SSE |
| GET /api/weather | City-based meal suggestion with a time-of-day fallback |
| POST /api/room | Create a shared room and receive its ID |
| POST /api/room/{code} | Send `{}` to read, or one action at a time. Use `add` plus display name, `vote` 0 or 1, `remove`, or host-only `merge` with the latest revision. |

### Failure handling

Invalid HTTP request bodies usually return 422, missing credentials 401, rejected origins 403 and rate limits 429 with Retry-After. The HTTP tool wrapper returns 400 for tool errors. In an MCP session inspect `isError`. For chat inspect the last event for `error`, `clarify` or `refused` before offering actions. If a profile conflicts with a dish, ask for another selection. Never remove an allergy or raise the cap automatically.
