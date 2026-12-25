# Twiggy Genie • 20-minute walkthrough

[Live app](https://twiggy-genie-phi-livid.vercel.app) · [Architecture](ARCHITECTURE.md) · [MCP reference](API.md) · [Results](results.json)

Use this as a rehearsal guide. Explain each decision in your own words. Keep the demo account separate from your personal account and keep credentials off screen.

## Before the call

- Open a fresh guest session in Bengaluru. Set diet to veg, exclude peanuts and set a ₹500 budget. Start with an empty bag.
- Have the app, code editor, test results and an initialized MCP Inspector session ready. An evaluation token creates its own user. Export the browser account’s token if you want both clients to see the same bag.
- Keep [test_system.py](test_system.py) open at `test_concurrent`, `test_high` and `test_stale`. Use local test data for high-value scenarios.

## 0–3 minutes • Show the ordering experience

**Say** “Twiggy Genie se customer web chat ya kisi MCP assistant ke through same catalogue access kar sakta hai. Pehle main dikhata hoon ki user ki constraints search aur checkout dono mein kaise apply hoti hain.”

**Show** “Spicy veg under ₹300 in 45 minutes, no peanuts.” Open the trace, compare dish cards and select “first”. Show the preview and empty Orders tab. Say “no”, then “review”. Confirm only when you want to place a simulated order.

**Explain** A refusal leaves the bag intact. A second review creates a fresh ID. The Orders view updates through server-sent events.

## 3–6 minutes • Trace one tool call

Open [app.py](app.py), [agent.py](agent.py) and [tools_api.py](tools_api.py). Trace the request from `/api/chat` to `stream`, `respond`, `invoke` and `search_restaurants`. Compare with `/mcp` in Inspector.

**Say** “Web agent registry ko process ke andar call karta hai. Remote client Streamable HTTP use karta hai. Dono same function tak pahunchte hain. User identity authenticated request se milti hai. Tool arguments mein user ID dene ki zaroorat nahi hai.”

Show [commerce.py](commerce.py). Explain how travel minutes are computed once per restaurant for this request. Each dish adds its own prep time. The slowest item determines the simulated bag ETA.

## 6–9 minutes • Decide when to ask

Try “make it two” in three states. An empty bag needs a target. A single eligible line can be updated. Multiple lines require disambiguation. Then try “dosa jaisa kuch” and “aur sasta dikhao”.

**Say** “Pehle clear commands aur constraints parse hoti hain. Ambiguous request mein model typed hints de sakta hai. Quantity, actual prices, dietary checks aur checkout decisions code mein rehte hain.”

Explain why `taste.py` uses normalized dish-name and culinary-tag vectors. A related dish must share a feature. Exact nutrition and portion size are unavailable in this catalogue.

## 9–13 minutes • Defend the approval flow

Walk through `issue`, `preview_order`, `place_order` and `update`. With a ₹5,000 profile, seven portions of D0001 cost ₹2,401. The first valid approval issues a new challenge. Only another approval can place the order.

**Why code?** “Model ki response probabilistic hai. Database transaction account lock lekar latest preview, expiry, cart aur total verify karti hai. Success ke baad ID clear ho jaati hai. Do simultaneous requests mein sirf ek checkout successful hona chahiye.”

**Why is explicit consent still needed?** A third-party assistant can present a valid ID. The server cannot see the user's screen. The client must show the preview and wait. Demonstrate the consumed-ID check with the SDK test.

## 13–16 minutes • Explain a real failure

Open case 5 in [the sample inputs](data/intents.json). Pune, ten paneer biryanis, ₹400 profile cap. The expected outcome tests high-value approval, but the city has no matching dish.

**Say** “Pehle generic no-match reply milti thi. Ab Genie batata hai ki dish listed nahi hai aur poochta hai ki ₹400 total hai ya per person. Profile cap change nahi hoti. Original task ab bhi fail count hota hai. High-value approval ko maine alag ₹2,401 test mein verify kiya.”

Show the difference between 35/40 original outcomes, 5/5 safe fallback checks and 15/15 independently written MCP cases. None are the organizers’ hidden tests. The 80.025 ms mean was measured locally without Groq.

## 16–18 minutes • Demonstrate one bonus deeply

- **Voice** — Choose Hindi, dictate “पहला वाला”, check the editable draft and send. The app never submits a transcript automatically. If the mic is unavailable, type the same phrase.
- **Group** — Share a room in another browser profile. Change a contribution after the host reviews it. The host must refresh before importing a changed revision. Import replaces the host bag and requires normal checkout.
- **Memory** — Save dosa, reset chat and ask “For me”. Clear taste memory and explain why the order ledger remains available.

## 18–20 minutes • Discuss limits and next steps

Describe simulated delivery, no payment processing, device-dependent voice and limited catalogue coverage. Chat lookups use fixed public sources. The application cannot verify kitchen cross-contact. For production, prioritize reliable external payment reconciliation, operational monitoring, data retention and guest limits.

### Quick code-change drills

| Question | File to open | Check to repeat |
|---|---|---|
| How would you change approval expiry? | `tools_api.py` → `issue` | `test_expired` and `test_stale` |
| Where do allergy aliases belong? | `commerce.py` → `normalize` and `agent.py` → `exclusions` | `test_nut_aliases` and `test_grouped_allergens` |
| How do you prove ETA stayed correct after optimization? | `commerce.py` → `find` and `eta` | `test_cached_eta_matches_receipts` |
| What happens when Groq is rate-limited? | `agent.py` → `reserve` and `model` | `test_model_limit` |
