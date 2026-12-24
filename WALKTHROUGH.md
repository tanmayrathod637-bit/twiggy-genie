# Tanmay's 20-minute walkthrough

**0–3 min · Live order**  
Profile mein Bengaluru, veg, peanut aur ₹300 select karo. “Spicy veg under ₹300 in 30 minutes, no peanuts” bolo. Tool trace kholo. Dish select karke preview dikhao. Orders tab khaali hona chahiye jab tak approval na mile.

**3–6 min · Same tools**  
Show app.py, tools_api.py and smoke.py. Genie SDK registry ko directly call karta hai. External client HTTP use karta hai. Dono ka validation same function mein hota hai. Show how the eval endpoint creates a new profile and token.

**6–9 min · Ask or act**  
Empty bag ke saath “make it two” mein target missing hai. Ek item ho to quantity clear hai. Do items ho to clarification chahiye. Show agent.py and try the same words in each state. Explain Groq is optional search planning. Show which model actually ran in the tool trace.

**9–13 min · Confirmation**  
AI galat action suggest kar sakta hai. Database transaction mein user lock, latest cart, amount, expiry aur consumed preview validate hote hain. Show test_stale and test_concurrent. With a fresh ₹5,000 budget, seven D0001 cost ₹2,401. First confirmation rotates the ID. Second one can create exactly one order.

**13–16 min · Evals**  
Open results.json. Case 5 asks for ten paneer biryanis in Pune with ₹400. No matching dish is listed in Pune. First version returned a generic no-match response. Updated search can offer explicitly labelled alternatives where the same limits allow them. This case is still a miss. Do not claim a successful expensive checkout. Demonstrate the separate high-value test.

**16–18 min · Bonuses**  
Demonstrate a shared room in two separate browser profiles. Show member totals, ready votes, host import, preview and SSE. Voice requires microphone permission. Time-based suggestions remain available if weather fails.

**18–20 min · Limits**  
Explain simulated delivery, coordinates, free-tier limits and the difference between these local checks and the organizers' hidden tests. Be ready to modify a validation or test live.
