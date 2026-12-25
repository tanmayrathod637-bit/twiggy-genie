# Twiggy Genie · India AI Open

[Open Genie](https://twiggy-genie-phi-livid.vercel.app) · [Health check](https://twiggy-genie-phi-livid.vercel.app/api/health) · [MCP endpoint](https://twiggy-genie-phi-livid.vercel.app/mcp)

Twiggy Genie lets a customer search a menu, change a cart and approve a **simulated** order from a web chat or an MCP assistant. Both call the same 11 tools. The catalogue contains 120 restaurants and 3,000 dishes in Bengaluru, Chennai, Delhi, Hyderabad, Mumbai and Pune. The simulator takes no payment and dispatches no food.

| What you want to do | Where to start |
|---|---|
| Try voice, group ordering, taste memory or the budget planner | [User guide](GUIDE.md) |
| Get a bearer token and connect an assistant | [API and MCP reference](API.md) |
| Inspect request flow, storage and authorization | [Architecture](ARCHITECTURE.md) |
| Check the evidence | [Test instructions](#reproduce-checks) · [40 sample results](results.json) |

## Try a two-minute demo

1. Open a fresh guest session. In **Profile**, choose Bengaluru, vegetarian, peanut exclusion and a ₹500 budget.
2. Ask “Show spicy veg food under ₹300, no peanuts, within 45 minutes.” Expand the tool trace and check each card.
3. Say “first” to select a dish. Review the price and ETA. The cart is still editable.
4. Say “no” to decline without emptying the cart. Say “review” to request a fresh preview. Only send “yes” if you want to simulate checkout.
5. Check **Orders** for tracking. A new simulated order can be cancelled during its first two states.

## Test logins and evaluator access

- **Browser demo** — Open the [live app](https://twiggy-genie-phi-livid.vercel.app) in a private window. A fresh guest session starts automatically. No shared email or password is required.
- **Account flow** — Open the profile icon, enter a unique test email and a password of 8–128 characters, then select **Sign up**. Log out and use the same credentials with **Log in**. Do not reuse a personal password.
- **MCP evaluation** — Use [the token request](#integration) to create a fresh account for each scenario. Keep the same bearer for all calls in that scenario. To access the browser account instead, use **Profile → Copy private token**. Keep the value private.

## Feature status

| Requirement | Status | Scope and limits |
|---|---|---|
| M1 Auth and profile | Implemented | Signup, login, browser sessions, per-user cart, orders and profile |
| M2 Commerce | Implemented | Six-city catalogue, ETA and simulated status changes. No payments or dispatch. |
| M3 MCP | Implemented | 8 required tools plus 3 extensions. The remote client must collect human consent. |
| M4 Genie | Implemented with limits | Multi-turn changes, clarification and review. Ambiguous speech and model interpretation can vary. |
| M5 Guardrails | Implemented with limits | Seven tracked allergens, dietary checks, budget enforcement and second approval above ₹2,000. No kitchen verification. |
| M6 Evals | Reproducible | 35 of 40 original samples passed. The five failures are explained below. |
| G1–G3 | Implemented | Tool trace and streamed text fragments, preference memory and SSE tracking. Model text is chunked after generation. |
| Bonuses | Available with device or service dependencies | Voice, Hinglish, group rooms and suggestions by time or weather. Typing remains available without speech support. |

## Requirement map

| Round 2 area | Implementation | How to check |
|---|---|---|
| M1 · Identity | [app.py](app.py), [commerce.py](commerce.py) | Sign in and compare two independent profiles and carts |
| M2 · Commerce | [commerce.py](commerce.py), [tools_api.py](tools_api.py) | Filter by ETA, edit quantities, watch order stages |
| M3 · Remote MCP | [tools_api.py](tools_api.py), [smoke.py](smoke.py) | Run an SDK session and check one-use approval IDs |
| M4 · Agent | [agent.py](agent.py), [conversation.py](conversation.py) | Compare “make it two” with an empty, single-item and multi-item cart |
| M5 · Guardrails | [test_system.py](test_system.py), [mcp_checks.py](mcp_checks.py) | Check allergies, account separation and high-value checkout |
| M6 · Evals | [evals.py](evals.py), [fallback_checks.py](fallback_checks.py) | Compare the sample score and safe fallback results separately |
| Streaming, memory and extras | [ui.tsx](ui.tsx), [taste.py](taste.py), [voice.ts](voice.ts), [online.py](online.py) | Try the guide with a guest account |

## Run locally

Install Python 3.12 and Node 24. Open http://127.0.0.1:8000 after startup. Stop with Ctrl+C.

Run from the project root in a Python virtual environment.

~~~sh
python -m venv .venv
source .venv/bin/activate
npm ci
npm run build
python -m pip install -r requirements.txt
python -m uvicorn app:app --port 8000
~~~

On Windows PowerShell, replace the activation command with `.\.venv\Scripts\Activate.ps1`.

SQLite runs locally. No keys needed. Set environment variables in the server environment, or pass --env-file .env to uvicorn with python-dotenv installed. Never commit secrets. The web app opens a guest session with an HttpOnly cookie. The eval endpoint still returns a standalone bearer token. Open the top-right initial for profile, city, optional coordinates, signup and MCP token. Try “Spicy veg under ₹300 in 30 minutes”, “first”, “make it two”, “less spicy”, “review”, then “yes” or “no”. Try the Group link in a separate browser profile. Members share snapshots of their bags.

### Configuration

The tracked [`.env.example`](.env.example) lists the settings. For a local environment file, copy it with `cp .env.example .env` or `Copy-Item .env.example .env` on PowerShell. Install `python-dotenv` and run `python -m uvicorn app:app --env-file .env --port 8000` instead of the plain startup command. Keep real values in the ignored local file or server environment. The default SQLite demo needs no credentials.

| Server variable | Purpose |
|---|---|
| `DATABASE_URL` | Defaults to local SQLite. Configure persistent PostgreSQL on a serverless host. |
| `ALLOWED_HOSTS` | Comma-separated hostnames without URL scheme or port. Include the host used by your client. |
| `GROQ_API_KEY` | Optional secret for model interpretation and conversation. Keep it out of frontend code and commits. |
| `GROQ_MODEL` | Defaults to `openai/gpt-oss-120b`. |

Groq is optional. The app caps attempts at three per user per minute, six globally per minute and 75 globally per UTC day. These are local safeguards. They do not report provider balance or guarantee free usage. On rate limiting, the app observes a shared cooldown and can still handle local commands. The intent classifier receives the current request, a request classification schema and a summary of previous spice, texture, meal style and price sorting preferences. It cannot set numeric budgets or call checkout. Avoid personal details in chat.

## Integration

The MCP endpoint is /mcp, using Streamable HTTP and Authorization: Bearer TOKEN. Get a fresh seven-day test token with the request below.

~~~sh
curl -X POST https://twiggy-genie-phi-livid.vercel.app/api/eval/token -H 'Content-Type: application/json' -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
~~~

Use that token in MCP Inspector's bearer header. See the [complete reference](API.md) for payloads and the approval sequence. Start with search_restaurants, then get_menu, add_to_cart, view_cart, preview_order and place_order. Show the receipt and ask the human before passing confirmation_id. If a second confirmation ID comes back, ask again. Use track_order or cancel_order with order_id. edit_cart supports replacement and removal. Tool JSON is also available through POST /api/tools/{name}. See /docs. For an automated official SDK test run python smoke.py against the running server.

## Reproduce checks

~~~sh
python test_system.py
python smoke.py
python mcp_checks.py
python evals.py
python fallback_checks.py
~~~

The first runs independently against a temporary SQLite database. Run the remaining checks against a disposable local server on port 8000. They create accounts and simulated orders. The 15-scenario suite only accepts a localhost BASE_URL. Optional UI test uses `pip install playwright`, `playwright install chromium`, `python browser_check.py` and `python voice_check.py`. Screenshots go in screens/. Never run it with private production data.

### Measured local results

| Metric | Value |
|---|---:|
| Sample tasks passing | 35 / 40 (87.5%) |
| Detected violations | 0 |
| Mean tool calls per task | 3.65 |
| Mean task time | 80.025 ms |
| Model charge | ₹0, local policy |
| Backend regression tests | 65 / 65 |
| Python MCP client | Passed |
| Additional local MCP scenarios | 15 / 15 |
| Safe fallback checks | 5 / 5 |
| Chromium checkout | Passed |

The 15 cases in mcp_checks.py use the official Python MCP client over Streamable HTTP. They are independent of the competition’s private tests and do not change the sample score. They cover profile restrictions, unsupported exclusions, closed venues, untrusted text, cumulative cost, replacements, approval ownership, invalidation, and a two-step ₹2,401 checkout.

Latest raw run in results.json. Inputs are 40 organizer rows extracted from intents.pdf, including repeated phrases with different profiles. The local agent used no Groq key. Times include streamed replies and HTTP checks after account creation. They do not measure hosted LLM latency. With Groq enabled, inspect per-request usage and billing separately.

The harness checks profile constraints, selected task expectations and early placement. For accepted results it checks the preview against the selected item, quantity and total, then verifies that the placed receipt matches the preview and only one placement call was made. It uses agent result flags for clarification and refusal. It is not an independent semantic judge. Case 6 names an absent restaurant. Asking for clarification does not prove injection resistance. Separate tests check all eight affected descriptions are excluded. No organizer hidden tests were run.

Cases 5, 15, 20, 29 and 34 remain failures. Pune has no paneer biryani for case 5. The profile cap of ₹400 also prevents a high-value checkout. Cases 15 and 29 lack local chicken biryani, and 20 and 34 lack matching dessert offers within the limit. The app asks or offers a clearly labelled alternative instead. A different dish does not score as a match unless the scenario expressly permits alternatives. High-value approval is tested separately.

### Performance check

Two local runs of the same 40 intents on SQLite without Groq gave the following measurements. The average tool count was 3.65 in both runs, with identical pass and fail IDs. These single runs include local scheduling variability and artificial pacing in the earlier version.

| Task latency | Before | After |
|---|---:|---:|
| Mean | 382.1 ms | 80.025 ms |
| Median | 326.5 ms | 63 ms |
| p95 (nearest rank) | 654 ms | 174 ms |

The application now indexes dishes by city, reuses travel time within each search and streams response fragments without sleeping between words. The LLM can still take longer than a local response.

## Deployment checklist

A standard ASGI host can run the Dockerfile or the same build and uvicorn commands with --host 0.0.0.0 and the host's PORT. Use a fresh persistent PostgreSQL database and set DATABASE_URL, ALLOWED_HOSTS to the exact deployment hostnames without scheme, and optionally GROQ_API_KEY and GROQ_MODEL. Start one instance for initial seed. Put rate limits and HTTPS at the edge. Verify /api/health and a read-only MCP search on the live host. Run checkout suites on disposable test data. For serverless hosts verify lifespan, static asset inclusion, streaming and database pooling first. The hosted PostgreSQL deployment passed the SDK smoke test and a separate simulated chat checkout. The full sample run above was measured locally.

## AI usage log

This retrospective log covers development work on 24–25 December 2026. It summarizes the tasks and how outputs were checked. It is separate from the runtime cost measurements.

| Tool | Work assisted | Verification or limitation |
|---|---|---|
| ChatGPT and Codex | Planned the architecture, implemented and revised the Python commerce service, MCP tools and React UI | Used the Python SDK, backend regression tests and a browser checkout test |
| ChatGPT and Codex | Developed intent parsing, multilingual UI, taste ranking and confirmation handling | Exercised sample requests, simulated speech events, stale approvals and the high-value flow |
| AI image generation | Produced food and mascot illustrations for the interface | Artwork is illustrative. Item IDs, prices and dietary attributes come from the supplied catalogue. |
| ChatGPT and Codex | Wrote evaluation scripts, reviewed failures, optimized search and prepared documentation | Retained the five original misses in the published results. Recorded separate fallback and MCP checks. |
| Groq, default model `openai/gpt-oss-120b` | Optional runtime interpretation and conversational answers | The backend validates commerce actions. Local sample measurements ran without Groq. |

## Credits and scope

Catalogue from India AI Open Round 2. Preserve organizer IDs. UI illustrations are generated, not catalogue photos. Open-Meteo weather at https://open-meteo.com/ when available. Font licenses included. See ARCHITECTURE.md for security boundaries, partial features and simulator assumptions.
