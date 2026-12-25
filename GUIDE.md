# Using Genie

[Live app](https://twiggy-genie-phi-livid.vercel.app) · [Project overview](README.md)

## Change an order before confirming

Try “mujhe teekha khana chahiye bina peanut”, “pehli”, “isko do kar do”, “kam teekha dikhao”, then “first”. Check the new preview before confirming. Say “nahi” to dismiss the confirmation. Use “reset” to forget conversational filters while keeping the cart and profile. Each new selection clears the previous chat approval. A guest with several cart lines can answer a quantity clarification with “first” or “second”.

## Meal planning and explanations

Open **Budget Optimizer** in Discover or Ask Genie. Try “Hum 3 log hain, ₹600 hain, kuch spicy aur sweet bhi chahiye”. Set the profile limit to ₹600 or higher to allow the full amount. The planner uses one savoury portion per person and optionally one shared dessert. It counts existing bag items against the total and applies the lower of the user's requested limit and profile limit. It can combine different restaurants in this simulator.

The authenticated MCP tool `optimize_budget` accepts `{"people":3,"budget":600,"min_spice":4,"dessert":true}`. Its plan ID is valid for up to five minutes. Call `add_budget_plan` with that ID only after the user selects the plan. The usual preview and explicit approval steps still apply.

**Why this dish?** shows the portion cost, bag or plan total, delivery estimate, spice and allergen information on menu and chat recommendations. **Craving DNA** under Orders counts actual portions from non-cancelled orders. Its budget metric counts orders costing at most 80% of the profile budget recorded at checkout. This is descriptive history, not a prediction.

## Budget, food exclusions and sessions

“Without peanuts or dairy” excludes both. For whole-rupee prices, “below ₹114” excludes ₹114, while “up to ₹114” allows it. Updating the profile removes incompatible items, keeps affordable quantities in ascending dish ID order, and clears any approval. Review the bag after profile changes.

Web sessions use a seven-day HttpOnly SameSite Strict cookie, marked Secure on Vercel and HTTPS. Existing browser credentials migrate on first visit. Copy private token creates a separate seven-day MCP token. Logging out of the browser ends the browser session only.

The database enforces fixed one-minute request windows. Per peer, guest creation allows 60 attempts, eval token issuance 120, signup 15 and login 30. Login also allows 10 attempts per normalized email and MCP token export allows 10 per user. A limited request returns HTTP 429 and Retry-After. Peer addresses may be shared behind proxies.

## Safe alternatives

The separate fallback suite passed 5 of 5 local scenarios. The unchanged sample evaluation still records all five as failures. Run python fallback_checks.py with the server running. These tests use fresh profiles, verify dish IDs against the catalogue, check the city, opening status, quantity, price, diet and listed allergens, preview a selected alternative, decline checkout and confirm there is no order.

When a dish is missing, Genie looks for dishes sharing an ingredient and preserves the requested quantity. A bulk request for five or more portions can prompt a total versus per-person question. Per-person answers cannot raise the profile cap. For a different category, Genie asks permission before suggesting dishes. If the budget is too low, it may quote the minimum eligible total within the profile cap and asks for a new limit. Only an explicit amount changes the budget. A reply to an alternatives question never authorizes checkout.

## Try conversational search

Start with “pet bharna hai under 400”, then “jeb thodi tight hai”. Genie keeps the filling preference and price ceiling while sorting by price. “Gym se aaya hu” looks for protein-related ingredient names. “Ghar jaisa” and “kuch halka” suggest homestyle and lighter options. These are estimates from dish names. The catalogue does not verify serving sizes or nutrient amounts.

“Kal wala” checks yesterday in India among the last 30 non-cancelled orders. A suggestion still needs selection and review. A question like “cancel order kaise kare?” opens help and clears pending checkout approval.

## Conversations and online sources

Ask “Biryani aur pulao mein kya farak hai?” and then “aur batao”. General questions use the existing Groq model and shared quota. The previous informational turn can supply context for 15 minutes. Typed menu suggestions include local examples in Hindi, Marathi, Gujarati, Tamil, Telugu, Kannada and Bengali. Try “मुझे पनीर ₹400 के अंदर चाहिए”. Local translations cover common menu terms and some spelling variants. Complex requests, voice recognition accuracy and full translations of checkout errors vary.

The web feature searches specific public sources. It does not browse arbitrary pages. No extra API key is required.

- “Search web masala dosa” searches English Wikipedia. The answer panel links to the matching pages.
- “News India” lists recent headlines from Google News RSS. Open the links to read the reporting.
- “Aaj ka mausam?” uses Open-Meteo current conditions in the delivery city. An explicit supported city such as “weather in Indore” overrides it.

Live results depend on network and provider availability. If a lookup fails Genie reports the failure. With no model quota left, the app can still show source extracts, headlines, weather and local menu suggestions. General answers without links are model responses. Keep private information out of messages. The online query goes to the relevant provider.

## Taste memory and related dishes

Tap ♡ on an Explore or chat card, or say “Yaad rakho mujhe dosa pasand hai”. Set preferred spice in Profile → Taste memory or say “Remember I like spicy food”. Use “For me under ₹400” for recommendations, or “Dosa jaisa kuch” for other dishes with similar characteristics. Follow with “aur sasta dikhao”. Selecting a suggestion still requires the standard preview and confirmation.

- Taste preferences persist independently of chat resets for the same account. Sign in to use them across devices. Guest profiles are tied to the guest session.
- Up to 12 saved favourites and a spice preference affect ranking. The top five dish families from up to 30 most recent non-cancelled orders contribute to “For me”. Tap × to remove a pin. Clear taste memory also excludes past orders from this ranking. Order history, Craving DNA and explicit “My usual” remain available.
- MCP search_restaurants accepts optional personalized=true and similar_to="dosa". Fixed culinary tags and dish-name tokens support local cosine similarity without a paid embedding API. Coverage depends on the catalogue. No tag is used to certify allergen safety.

## Multilingual dictation and read-aloud

Choose the microphone language on the left of the composer. The eight settings are English (India), Hindi including Hinglish, Marathi, Gujarati, Tamil, Telugu, Kannada and Bengali. Tap the mic, speak, then check the draft before pressing Send. Example flow in Hindi: “मुझे तीन सौ रुपये के अंदर पनीर चाहिए बिना मूंगफली के” → “पहला वाला” → “कार्ट दिखाओ” → “नहीं”. An exact affirmative such as “हाँ” still needs a valid preview and manual submission.

Select Listen under a reply to play it once, Stop to interrupt or Voice on for automatic playback. A matching device voice and browser speech support are required. Mixed-language recognition and pronunciation vary. The app sends only submitted text to chat. The browser or OS speech service may process audio remotely. Only the microphone language setting is stored locally by this feature.

For a repeatable browser check, run the app locally, install Playwright and Chromium, then run `BASE_URL=http://127.0.0.1:8000 python voice_check.py`. The test uses simulated speech events with real chat and cart requests. It does not measure microphone accuracy or audio quality.

## Food preferences in voice transcripts

Try “Kuchh krunchi ho, thoda sa tika aur saste budget mein”. Genie interprets “thoda teekha” as spice level 2–3 out of 5. “Sasta” sorts eligible dishes by price without inventing a budget. The optional MCP search flags are crunchy and cheapest_first. Texture is inferred from typical dish names because the dataset has no texture labels. When only the texture constraint fails, the agent can offer labelled alternatives while keeping diet, allergen, price and ETA filters.

## Correcting a search

“Under ₹2” imposes a hard limit. “Do rupees ka nahi, kuch sasta” clears that chat limit and sorts affordable options within the profile budget. “₹2 nahi 200” sets a new cap of ₹200 or the profile budget, whichever is lower. If Genie asks for a new limit, you can reply with just the amount. “Reset budget” clears the chat cap without changing the cart or dietary filters. Follow up with “which one is fastest” to compare visible dishes or “aur dikhao” for other matches.

## Group ordering and tracking

- Tap the microphone in a supporting browser, allow access and dictate a dish. Check the transcript and press Send. Voice playback uses the browser voice when available. A spoken confirmation also requires sending the draft.
- Open Group and create a link. In a separate browser profile, open the invite, choose the same city, add dishes and share the bag. Share again to update, vote ready or withdraw. The host sees the combined total and can replace their bag with the group picks. Votes are informational. Import and checkout are separate actions.
- After ordering, ask for “my usual” to see a frequent dish or “repeat” for a suggestion from the last order. Cancelled orders are excluded. Both paths ask for a selection and checkout confirmation.
- Discover uses Open-Meteo at the city centre estimated from restaurant coordinates. If weather is unavailable, recommendations use Indian meal times. Dietary filters and the profile budget apply.
- Watch the status bar in chat or Orders. The simulator advances every 30 seconds and the authenticated event stream pushes changes. No real food is purchased.
