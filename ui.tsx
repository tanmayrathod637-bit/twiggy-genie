import React, { useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import { SpiceOrbit, Tadka } from "./brass";
const moods = ["Chaat", "Dosa", "Biryani", "Gulab Jamun"];
const headers = () => ({
  "Content-Type": "application/json",
  "X-Twiggy-Web": "1",
});
async function api(path: string, data?: any, method = data ? "POST" : "GET") {
  const r = await fetch("/api/" + path, {
    method,
    headers: headers(),
    body: data ? JSON.stringify(data) : undefined,
  });
  let x = await r.json();
  if (!r.ok)
    throw Error(
      typeof x.detail === "string"
        ? x.detail
        : x.detail?.[0]?.msg || "Please check the details",
    );
  return x;
}
const tool = (n: string, a = {}) => api("tools/" + n, a);
async function lines(
  path: string,
  onLine: (x: any) => void,
  data?: any,
  signal?: AbortSignal,
) {
  let r = await fetch("/api/" + path, {
    method: data ? "POST" : "GET",
    headers: headers(),
    body: data ? JSON.stringify(data) : undefined,
    signal,
  });
  if (!r.ok) throw Error("Connection failed. Sign in again.");
  let reader = r.body!.pipeThrough(new TextDecoderStream()).getReader(),
    buffer = "";
  for (;;) {
    let { value, done } = await reader.read();
    if (done) break;
    let chunks = (buffer + value).split("\n");
    buffer = chunks.pop()!;
    for (let line of chunks)
      if (line.trim()) onLine(JSON.parse(line.replace(/^data: /, "")));
  }
}
let boot: Promise<any>;
async function start() {
  // Migrate the previous client once. Future sessions use HttpOnly cookies.
  const legacy = localStorage.getItem("twiggy");
  const r = await fetch("/api/web/session", {
    method: "POST",
    headers: {
      ...headers(),
      ...(legacy ? { Authorization: "Bearer " + legacy } : {}),
    },
  });
  if (!r.ok) throw Error("Could not open the kitchen. Please try again.");
  const result = await r.json();
  if (legacy) localStorage.removeItem("twiggy");
  return result;
}
const mic = (
  <svg
    width="23"
    height="23"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
  >
    <rect x="9" y="2" width="6" height="13" rx="3" />
    <path d="M5 10a7 7 0 0 0 14 0M12 17v5M8 22h8" />
  </svg>
);
const mascot = <span className="momo" aria-label="Genie"></span>;
// Artwork follows the row order of the 5 × 6 kitchen sheet.
const kitchen = [
  "Dabeli",
  "Pani Puri",
  "Vada Pav",
  "Aloo Paratha",
  "Chole Bhature",
  "Medu Vada",
  "Rava Upma",
  "Millet Khichdi",
  "Lemon Rice",
  "Schezwan Fried Rice",
  "Veg Manchurian",
  "Paneer Biryani",
  "Egg Biryani",
  "Egg Fried Rice",
  "Chicken Kathi Roll",
  "Chettinad Chicken",
  "Kung Pao Chicken",
  "Grilled Chicken Bowl",
  "Mutton Biryani",
  "Rogan Josh",
  "Fish Fry",
  "Prawn Curry",
  "Crab Masala",
  "Rasmalai",
  "Peanut Chikki",
  "Fruit Custard",
  "Chilli Paneer",
  "Paneer Butter Masala",
  "Bhel Puri",
  "Quinoa Salad",
];
function Plate({ name }: { name: string }) {
  const tile = kitchen.indexOf(name.split(" (")[0]);
  if (tile >= 0)
    return (
      <span
        className="plate"
        aria-hidden="true"
        style={{
          backgroundImage: "url(/assets/kitchen.webp)",
          backgroundSize: "500% 600%",
          backgroundPosition:
            (tile % 5) * 25 + "% " + Math.floor(tile / 5) * 20 + "%",
        }}
      />
    );
  const idx = [
    /kadai paneer|paneer butter|chilli paneer/i,
    /dal makhani/i,
    /butter chicken/i,
    /jeera rice/i,
    /pav bhaji/i,
    /dosa/i,
    /chicken biryani/i,
    /veg dum biryani/i,
    /sprouts/i,
    /paneer tikka/i,
    /noodles/i,
    /idli/i,
    /gulab/i,
    /brownie/i,
    /chaat|bhel/i,
    /thali/i,
  ].findIndex((r) => r.test(name));
  if (idx < 0)
    return (
      <span className="cloche" aria-hidden="true">
        <svg viewBox="0 0 100 80" fill="currentColor">
          <circle cx="50" cy="15" r="6" />
          <path d="M10 63a40 40 0 0 1 80 0zM2 67h96l-9 8H11z" />
          <path
            d="M23 53Q26 38 42 34"
            fill="none"
            stroke="white"
            strokeLinecap="round"
            strokeWidth="5"
          />
        </svg>
      </span>
    );
  return (
    <span
      className="plate"
      aria-hidden="true"
      style={{
        backgroundPosition:
          ((idx % 4) * 100) / 3 + "% " + (Math.floor(idx / 4) * 100) / 3 + "%",
      }}
    />
  );
}
function tilt(e: React.PointerEvent<HTMLElement>) {
  if (
    e.pointerType !== "mouse" ||
    matchMedia("(prefers-reduced-motion: reduce)").matches
  )
    return;
  const el = e.currentTarget,
    b = el.getBoundingClientRect();
  el.style.setProperty(
    "--rx",
    (0.5 - (e.clientY - b.top) / b.height) * 10 + "deg",
  );
  el.style.setProperty(
    "--ry",
    ((e.clientX - b.left) / b.width - 0.5) * 12 + "deg",
  );
}
const stages = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];
function Tracker({ order, open }: { order: any; open?: () => void }) {
  const step = stages.indexOf(order.status);
  return (
    <div className="tracking" role="status">
      <div className="row">
        <strong>{order.status.replaceAll("_", " ")}</strong>
        <span>₹{order.total}</span>
      </div>
      {step >= 0 && (
        <div className="stages" aria-hidden="true">
          {stages.map((stage, i) => (
            <span className={i <= step ? "filled" : ""} key={stage} />
          ))}
        </div>
      )}
      <div className="row">
        <small>
          {step < 0
            ? "Cancelled"
            : step === 4
              ? "Delivered"
              : "Next · " +
                stages[step + 1].toLowerCase().replaceAll("_", " ")}{" "}
          · Simulation
        </small>
        {open && <button onClick={open}>Orders →</button>}
      </div>
    </div>
  );
}
const lanes = [
  { name: "Chaat Chowk", dish: "Pani Puri", query: "Chaat" },
  { name: "Dosa Lane", dish: "Masala Dosa", query: "Dosa" },
  { name: "Mithai Gali", dish: "Gulab Jamun", query: "Gulab Jamun" },
];
function Planner({ budget, busy, send }) {
  return (
    <details className="planner">
      <summary>
        ₹　Budget Optimizer <small>Plan a meal for 1–12</small>
      </summary>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const a = new FormData(e.currentTarget);
          send(
            "Budget optimizer for " +
              a.get("people") +
              " people, total budget ₹" +
              a.get("total") +
              ", " +
              a.get("taste") +
              (a.has("sweet") ? " and one shared dessert" : ""),
          );
        }}
      >
        <label>
          People
          <input
            name="people"
            type="number"
            required
            min="1"
            max="12"
            defaultValue="2"
          />
        </label>
        <label>
          Total budget (₹)
          <input
            name="total"
            type="number"
            required
            min="1"
            max={budget}
            defaultValue={budget}
          />
        </label>
        <label>
          Taste
          <select name="taste">
            <option>Any spice</option>
            <option>Spicy</option>
            <option>Mild</option>
          </select>
        </label>
        <label className="sweet">
          <input type="checkbox" name="sweet" /> Add one shared dessert
        </label>
        <small>
          One savoury portion each. Includes your current bag. Your profile
          limit is ₹{budget}.
        </small>
        <button disabled={busy}>Find my combo →</button>
      </form>
    </details>
  );
}
function CravingDNA({ orders, explore }) {
  const history = orders.filter((o) => o.status !== "CANCELLED");
  const portions = history.flatMap((o) => o.items);
  const units = (items) => items.reduce((n, d) => n + d.quantity, 0);
  const n = units(portions);
  const countBy = (key: string) => {
    const counts = new Map<string, number>();
    for (const d of portions)
      counts.set(d[key], (counts.get(d[key]) || 0) + d.quantity);
    return Array.from(counts).sort(
      (a, b) => b[1] - a[1] || a[0].localeCompare(b[0]),
    );
  };
  const cuisines = countBy("cuisine");
  const sweets =
    /^(Gulab Jamun|Chocolate Brownie|Fruit Custard|Peanut Chikki|Rasmalai)\b/i;
  const saved = history.filter((o) => o.total <= o.budget * 0.8).length;
  const traits: [string, number, number][] = [
    ["Spicy · 4–5/5", units(portions.filter((d) => d.spice_level >= 4)), n],
    ["Sweet dishes", units(portions.filter((d) => sweets.test(d.name))), n],
    [cuisines[0]?.[0] || "Cuisine", cuisines[0]?.[1] || 0, n],
    ["Saved 20%+ of budget", saved, history.length],
  ];
  return (
    <section className="dna">
      <small>YOUR TASTE HISTORY</small>
      <h2>
        Craving <i>DNA</i>
      </h2>
      {!n ? (
        <p>Your first order will start your taste profile.</p>
      ) : (
        <>
          <p>
            {history.length} non-cancelled{" "}
            {history.length === 1 ? "order" : "orders"} · {n} portions · ₹
            {Math.round(
              history.reduce((sum, o) => sum + o.total, 0) / history.length,
            )}{" "}
            average order
          </p>
          <div className="traits">
            {traits.map(([name, num, den], j) => (
              <div key={j}>
                <div className="row">
                  <strong>{name}</strong>
                  <b>{Math.round((100 * num) / den)}%</b>
                </div>
                <progress max={den} value={num} aria-label={name} />
                <small>
                  {num} of {den} {j === 3 ? "orders" : "portions"}
                </small>
              </div>
            ))}
          </div>
          <h3>Most ordered</h3>
          <div className="chips">
            {countBy("name")
              .slice(0, 3)
              .map(([name, qty]) => (
                <button key={name} onClick={() => explore(name)}>
                  {name} × {qty} ↗
                </button>
              ))}
          </div>
          <details>
            <summary>How is this calculated?</summary>Spice, desserts and your
            most ordered restaurant cuisine count portions, including repeats.
            Savings compare each order with the profile budget saved at
            checkout. Cancelled orders are excluded.
          </details>
        </>
      )}
    </section>
  );
}

function App() {
  const [lane, selectLane] = useState(lanes[0]);
  const [motion, setMotion] = useState(
    () => localStorage.getItem("twiggy-parallax") !== "off",
  );
  const [reduced, setReduced] = useState(
    () => matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const tour = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    const change = () => setReduced(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);

  const [venue, selectVenue] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [sort, setSort] = useState("Recommended");
  const [special, setSpecial] = useState<any>();

  const [p, P] = useState<any>(),
    [h, H] = useState<any>(),
    [page, go] = useState(location.hash ? "Group" : "Discover"),
    [bag, B] = useState<any>({ items: [], total: 0 }),
    [orders, O] = useState<any[]>([]),
    [taste, setTaste] = useState<any>(null),
    [savingTaste, setSavingTaste] = useState(false),
    [error, E] = useState(""),
    [text, T] = useState(""),
    [chat, C] = useState<any[]>([]),
    [busy, F] = useState(false),
    [voice, V] = useState(false),
    [search, Q] = useState(""),
    [list, L] = useState<any>({ items: [] }),
    [weather, W] = useState<any>(),
    [room, R] = useState(location.hash.slice(1)),
    [group, G] = useState<any>(),
    [name, N] = useState("Friend"),
    [splash, S] = useState(
      !sessionStorage.seen &&
        !matchMedia("(prefers-reduced-motion: reduce)").matches,
    ),
    [listen, Listening] = useState(false),
    [timeLimit, Time] = useState(0),
    [rating, Rating] = useState(0);
  const recorder = useRef<any>(null),
    requestId = useRef(0);
  useEffect(
    () => () => {
      recorder.current?.abort();
      window.speechSynthesis?.cancel();
    },
    [],
  );
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [page, venue]);
  useEffect(() => {
    const root = tour.current;
    if (!root || reduced || !motion) return;
    const layers = Array.from(
      root.querySelectorAll<HTMLElement>("[data-depth]"),
    );
    let frame = 0;
    function draw() {
      frame = 0;
      const shifts = layers.map((el) => {
        const box = el
          .closest(".viewfinder,.food-tour,.stall-card")!
          .getBoundingClientRect();
        const offset = innerHeight / 2 - box.top - box.height / 2;
        const limit = box.height * (el.tagName === "IMG" ? 0.13 : 0.07);
        return Math.max(
          -limit,
          Math.min(limit, offset * Number(el.dataset.depth)),
        );
      });
      layers.forEach((el, i) =>
        el.style.setProperty("--shift", shifts[i] + "px"),
      );
    }
    function schedule() {
      if (!frame) frame = requestAnimationFrame(draw);
    }
    const observer = new ResizeObserver(schedule);
    observer.observe(root);
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    draw();
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
      layers.forEach((el) => el.style.removeProperty("--shift"));
    };
  }, [page, p, motion, reduced]);
  useEffect(() => {
    if (page !== "Discover" || !p) return;
    let active = true;
    setSpecial(undefined);
    tool("search_restaurants", {
      query: lane.dish,
      max_price: p.budget,
      limit: 1,
    })
      .then((r) => {
        if (active) setSpecial(r.items[0] ?? null);
      })
      .catch(() => {
        if (active) setSpecial(null);
      });
    return () => {
      active = false;
    };
  }, [page, p, lane]);
  const tasteVersion = useRef(0);
  async function updateTaste(data?: any) {
    const id = ++tasteVersion.current;
    if (data) setSavingTaste(true);
    try {
      const result = await api("taste", data);
      if (id === tasteVersion.current) setTaste(result);
    } catch (err) {
      E(err.message);
    } finally {
      if (data) setSavingTaste(false);
    }
  }
  useEffect(() => {
    if (p && ["Explore", "Ask Genie", "Profile"].includes(page)) updateTaste();
  }, [p, page]);
  async function refresh() {
    B(await tool("view_cart"));
  }
  useEffect(() => {
    window.onunhandledrejection = (e) => {
      E(e.reason?.message || "Please try again");
      e.preventDefault();
    };
    (boot ??= start()).then(({ health, profile, bag }) => {
      H(health);
      P(profile);
      B(bag);
    });
    sessionStorage.seen = "yes";
    const timer = setTimeout(() => S(false), 1500);
    return () => clearTimeout(timer);
  }, []);
  useEffect(() => {
    if (!p) return;
    let ac = new AbortController();
    W(null);
    api("weather")
      .then((w) => {
        if (!ac.signal.aborted) W(w);
      })
      .catch(() => {});
    (async () => {
      while (!ac.signal.aborted) {
        try {
          await lines("events", O, undefined, ac.signal);
        } catch {}
        await new Promise((r) => setTimeout(r, 2500));
      }
    })();
    return () => ac.abort();
  }, [p]);
  useEffect(() => {
    if (page !== "Ask Genie") return;
    if (
      chat.length <= 1 &&
      window.innerWidth >= 1024 &&
      document.documentElement.scrollHeight <= window.innerHeight
    ) {
      window.scrollTo(0, 0);
      return;
    }
    if (chat.at(-1)?.choices || chat.at(-1)?.plan) {
      bottom.current?.previousElementSibling?.scrollIntoView({
        block: "start",
      });
      return;
    }
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [chat, page, busy]);
  useEffect(() => {
    if (error) {
      let timer = setTimeout(() => E(""), 4700);
      return () => clearTimeout(timer);
    }
  }, [error]);
  useEffect(() => {
    if (page === "Explore" && p) {
      let active = true;
      setLoading(true);
      const timer = setTimeout(
        () =>
          (venue
            ? tool("get_menu", { restaurant_id: venue.id })
            : tool("search_restaurants", {
                query: search,
                max_eta: timeLimit || null,
                min_rating: rating,
                limit: 100,
              })
          )
            .then((x) => {
              if (active) L(x);
            })
            .catch((err) => {
              if (active) {
                L({ items: [] });
                E(err.message);
              }
            })
            .finally(() => {
              if (active) setLoading(false);
            }),
        240,
      );
      return () => {
        active = false;
        clearTimeout(timer);
      };
    }
  }, [search, page, p, timeLimit, rating, venue]);
  async function share(a = {}) {
    const seq = ++requestId.current;
    const response = await api("room/" + room, a);
    if (seq === requestId.current) G(response);
    if (a["merge"]) {
      C([]);
      await refresh();
      go("Bag");
      window.scrollTo(0, 0);
    }
  }
  useEffect(() => {
    if (room && page === "Group" && p) {
      let stop = false,
        timer: number;
      const poll = async () => {
        try {
          await share();
        } catch (e) {
          if (!stop) E(e.message);
          return;
        }
        if (!stop) timer = window.setTimeout(poll, 5000);
      };
      poll();
      return () => {
        stop = true;
        clearTimeout(timer);
      };
    }
  }, [room, page, p]);
  async function send(t = text, planId?: string) {
    if (!t.trim() || busy || recorder.current) return;
    T("");
    go("Ask Genie");
    F(true);
    let message: any = { user: t, tools: [], text: "" };
    C((prev) => [...prev, message]);
    try {
      await lines(
        "chat",
        (e) => {
          message = {
            ...message,
            ...e,
            text: e.text ?? message.text + (e.delta || ""),
            tools: e.tool ? [...message.tools, e.tool] : message.tools,
          };
          C((prev) => [...prev.slice(0, -1), message]);
        },
        { text: t, plan_id: planId },
      );
      if (message.taste_changed || message.order) await updateTaste();
      if (voice && window.speechSynthesis) {
        let a = new SpeechSynthesisUtterance(message.text);
        a.lang = "en-IN";
        speechSynthesis.speak(a);
      }
      await refresh();
      O(await api("orders"));
    } finally {
      F(false);
    }
  }
  function speak() {
    if (recorder.current) {
      recorder.current.stop();
      return;
    }
    window.speechSynthesis?.cancel();
    const Rec =
      (window as any).SpeechRecognition ||
      (window as any).webkitSpeechRecognition;
    if (!Rec) {
      E("Voice input unavailable here. Use Chrome or type your request.");
      return;
    }
    const rec = new Rec();
    recorder.current = rec;
    rec.lang = "en-IN";
    rec.onresult = (e) => {
      V(!!window.speechSynthesis);
      T(e.results[0][0].transcript.trim());
      go("Ask Genie");
    };
    rec.onerror = () => E("Microphone unavailable. You can type instead.");
    rec.onend = () => {
      recorder.current = null;
      Listening(false);
    };
    Listening(true);
    try {
      rec.start();
    } catch {
      rec.onend();
      E("Could not start your microphone. You can type instead.");
    }
  }
  async function profile(a: any) {
    const changed = await api("profile", a, "PATCH");
    if (changed.cart_adjusted)
      E(
        "Bag updated to match your new diet and budget. Please review quantities.",
      );
    P(await api("profile"));
    await refresh();
    C([]);
    go("Discover");
  }
  async function edit(i, n) {
    if (busy) return;
    F(true);
    try {
      B(await tool("edit_cart", { dish_id: i.id, quantity: n }));
      C((prev) =>
        prev.map((x) => ({
          ...x,
          preview: undefined,
          choices: undefined,
          plan: undefined,
        })),
      );
    } finally {
      F(false);
    }
  }
  async function add(id) {
    B(await tool("add_to_cart", { dish_id: id }));
    C((prev) =>
      prev.map((x) => ({
        ...x,
        preview: undefined,
        choices: undefined,
        plan: undefined,
      })),
    );
    go("Bag");
    window.scrollTo(0, 0);
  }
  function explore(q) {
    selectVenue(null);
    Time(0);
    Rating(0);
    setSort("Recommended");
    Q(q);
    go("Explore");
  }
  const loader = <Tadka ready={!!p} skip={() => S(false)} />;
  if (!p && error)
    return (
      <main className="center">
        <div>
          {error} <button onClick={() => location.reload()}>Retry</button>
        </div>
      </main>
    );
  if (!p) return loader;
  const count = bag.items.reduce((n, i) => n + i.quantity, 0);

  const hour = Number(
    new Date().toLocaleString("en-GB", {
      hour: "2-digit",
      timeZone: "Asia/Kolkata",
    }),
  );
  const meal =
    hour < 11
      ? "Breakfast"
      : hour < 16
        ? "Lunch"
        : hour < 19
          ? "Snack time"
          : "Dinner";
  const prompt = (
    <form
      className="prompt"
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
    >
      <b>≋</b>
      <input
        aria-label="Ask Genie"
        placeholder={
          listen ? "Listening…" : "Ask Genie about food or the world…"
        }
        value={text}
        onChange={(e) => T(e.target.value)}
      />
      <button
        type="button"
        aria-label={listen ? "Stop listening" : "Voice input"}
        aria-pressed={listen}
        disabled={busy}
        className="mic"
        onClick={speak}
      >
        {listen ? "■" : mic}
      </button>
      {text && (
        <button disabled={busy || listen} aria-label="Send">
          ➜
        </button>
      )}
    </form>
  );
  const awaiting = !!chat.at(-1)?.preview && !busy;
  const cart = (
    <aside>
      <div className="ticket">
        <h2>Your bag</h2>
        {!bag.items.length && <p>Ready for your first pick.</p>}
        {bag.items.map((i) => (
          <section key={i.id}>
            <Plate name={i.name} />
            <strong>{i.name}</strong>
            <div className="row">
              <small>
                ₹{i.price * i.quantity} · {i.eta} min
              </small>
              <div>
                <button
                  disabled={busy}
                  aria-label="Remove one"
                  onClick={() => edit(i, i.quantity - 1)}
                >
                  −
                </button>{" "}
                {i.quantity}{" "}
                <button
                  disabled={busy}
                  aria-label="Add one"
                  onClick={() => edit(i, i.quantity + 1)}
                >
                  +
                </button>
              </div>
            </div>
          </section>
        ))}
        <div className="row">
          <h3>Total</h3>
          <h3 aria-live="polite" className="bill" key={bag.total}>
            ₹{bag.total}
          </h3>
        </div>
        <div className="meter">
          {bag.eta > 0 && <strong>{bag.eta} min · </strong>}₹
          {Math.abs(p.budget - bag.total)}{" "}
          {bag.total > p.budget ? "over" : "left of"} ₹{p.budget}
          <progress value={bag.total} max={p.budget} />
        </div>
        {awaiting && page === "Ask Genie" ? (
          <p className="waiting">Awaiting confirmation</p>
        ) : (
          <button
            className="wide"
            disabled={busy || !bag.total}
            onClick={() => send("Review")}
          >
            Review order
          </button>
        )}
        <button className="plain" onClick={() => go("Group")}>
          Share a meal
        </button>
      </div>
    </aside>
  );
  function why(i, n = 1, turn?: any) {
    const limits = turn?.constraints ?? {};
    const cap = Math.min(p.budget, limits.budget ?? p.budget);
    const total =
      turn?.plan?.total ??
      bag.total + i.price * n - (turn?.old?.price || 0) * n;
    const allergies = [...new Set([...p.allergens, ...(limits.exclude || [])])];
    const deadline =
      limits.max_eta ??
      (page === "Explore" && !venue && timeLimit ? timeLimit : null);
    return (
      <details className="why">
        <summary>Why this dish?</summary>
        <ul>
          {turn?.plan && (
            <li>
              {turn.plan.message.includes("shared dessert") &&
              turn.plan.items.at(-1).id === i.id
                ? "The lowest-priced matching dessert to share."
                : "One of the lowest-priced options for a varied meal."}
            </li>
          )}
          {limits.min_spice >= 4 && i.spice_level >= 4 && (
            <li>Matches your request for spicy food.</li>
          )}
          {limits.max_spice <= 2 && i.spice_level <= limits.max_spice && (
            <li>Within your requested spice limit.</li>
          )}
          <li>
            {i.veg_type} · fits your {p.diet} profile
            {i.jain_friendly ? " · Jain-friendly" : ""}.
          </li>
          <li>
            {i.spice_level >= 4
              ? "Spicy"
              : i.spice_level <= 2
                ? "Mild"
                : "Medium"}{" "}
            · {i.spice_level}/5. Rated {i.rating} at {i.restaurant}.
          </li>
          <li>
            {i.eta} min estimated
            {deadline ? " vs " + deadline + " min requested" : ""}.
          </li>
          <li>
            {turn?.plan ? "Whole plan" : "Bag after this pick"} ₹{total} · ₹
            {Math.abs(cap - total)} {total <= cap ? "left from" : "over"} ₹{cap}
            .
          </li>
          {allergies.length > 0 && (
            <li>None of these listed for this dish: {allergies.join(", ")}.</li>
          )}
        </ul>
        Listed allergens: {i.allergens.join(", ") || "none"}. Confirm
        cross-contact with the kitchen.
      </details>
    );
  }
  function dish(i: any, click: () => void, title: string, n = 1, turn?: any) {
    const family = i.name.split(" (")[0];
    const saved = taste?.favourites.includes(family);
    return (
      <div className="dish" onPointerMove={tilt} key={i.id}>
        <Plate name={i.name} />
        <small>
          {i.restaurant} · ★ {i.rating}
        </small>
        <h3>{i.name}</h3>
        <b>
          {n > 1 ? n + " × ₹" + i.price + " = " : ""}₹{i.price * n} · {i.eta}{" "}
          min
        </b>
        <p>
          {i.veg_type} · Spice {i.spice_level}/5{" "}
          {i.jain_friendly ? " · Jain" : ""}
        </p>
        {why(i, n, turn)}
        <button onClick={click} disabled={busy}>
          {title}
        </button>
        {taste && (
          <button
            type="button"
            className="pinTaste"
            aria-label={
              (saved ? "Remove favourite " : "Save favourite ") + family
            }
            aria-pressed={saved}
            title={saved ? "Remove favourite" : "Save favourite"}
            disabled={savingTaste || busy}
            onClick={() =>
              updateTaste({ action: saved ? "remove" : "save", name: family })
            }
          >
            {saved ? "♥" : "♡"}
          </button>
        )}
      </div>
    );
  }
  const status =
    orders.find((o) => stages.slice(0, 4).includes(o.status)) || orders[0];
  const mine = group?.members.find((m) => m.mine);

  return (
    <>
      {splash && loader}
      <header>
        <button className="brand" onClick={() => go("Discover")}>
          twiggy
        </button>
        <button onClick={() => go("Profile")}>⌖ {p.city} ⌄</button>
        <nav>
          {["Discover", "Explore", "Ask Genie", "Orders", "Group"].map((x) => (
            <button
              key={x}
              className={page === x ? "active" : ""}
              onClick={() => {
                selectVenue(null);
                go(x);
              }}
            >
              {x}
            </button>
          ))}
        </nav>
        <button
          className="lime"
          onClick={() => {
            go("Bag");
            window.scrollTo(0, 0);
          }}
        >
          Bag ({count})
        </button>
        <button
          className="avatar"
          aria-label="Profile"
          onClick={() => go("Profile")}
        >
          {(p.email || "Guest")[0].toUpperCase()}
        </button>
      </header>
      {error && (
        <div role="alert" onClick={() => E("")}>
          {error}
        </div>
      )}
      {page === "Discover" ? (
        <>
          <div className="hero">
            <div className="intro">
              <label>
                ☀　 {p.city}　 /　 {meal}
              </label>
              <h1>
                Aaj kya
                <br />
                <i>khaoge?</i>
              </h1>
              {prompt}
              <div className="chips">
                <button onClick={() => go("Profile")}>
                  ₹{p.budget} budget　⌄
                </button>
                <button onClick={() => go("Profile")}>◉ {p.diet}　⌄</button>
              </div>
            </div>
            <div className="art">
              <img
                src="/assets/thali.webp"
                width={1672}
                height={941}
                fetchPriority="high"
                alt="Momo Genie with a mango-painted brass thali"
              />
              <SpiceOrbit />
              {["Kadai Paneer", "Dal", "Jeera Rice"].map((v, i) => (
                <button
                  key={v}
                  className={"spot s" + i}
                  onClick={() => explore(v)}
                  aria-label={"Explore " + v}
                >
                  + <span>{v}</span>
                </button>
              ))}
            </div>
          </div>
          <div className="food-tour" ref={tour}>
            <div className="tour-inner">
              <div className="tour-title">
                <h2>
                  Pick a <i>gali.</i>
                </h2>
                {!reduced && (
                  <button
                    className="motion-toggle"
                    aria-pressed={motion}
                    onClick={() => {
                      setMotion(!motion);
                      localStorage.setItem(
                        "twiggy-parallax",
                        motion ? "off" : "on",
                      );
                    }}
                  >
                    Parallax {motion ? "on" : "off"}
                  </button>
                )}
                <span className="food-stamp">
                  Food
                  <br />
                  tour
                </span>
              </div>
              <div className="postcard">
                <div className="viewfinder lanes" id="lanes">
                  <img
                    src="/assets/chowk.webp"
                    width={2022}
                    height={778}
                    data-depth=".25"
                    alt="Genie’s auto at the market gates"
                  />
                  {lanes.map((item, j) => (
                    <button
                      key={item.name}
                      data-depth={[-0.13, -0.075, -0.12][j]}
                      aria-controls="stall"
                      onClick={() => {
                        if (item !== lane) {
                          setSpecial(undefined);
                          selectLane(item);
                        }
                        document.getElementById("stall")?.scrollIntoView({
                          behavior: motion && !reduced ? "smooth" : "instant",
                          block: "center",
                        });
                      }}
                    >
                      {item.name}
                    </button>
                  ))}
                </div>
              </div>
              <div id="stall" className="stall-card">
                <div className="postcard">
                  <div className="viewfinder">
                    <img
                      src="/assets/stall.webp"
                      width={2021}
                      height={778}
                      data-depth=".26"
                      alt="A lantern-lit street food stall"
                    />
                  </div>
                </div>
                <div
                  className="food-ticket"
                  data-depth="-.11"
                  aria-live="polite"
                >
                  <small>{lane.name}</small>
                  <h3>{special?.name ?? lane.dish}</h3>
                  {special ? (
                    <>
                      <p>
                        {special.restaurant} · ₹{special.price} · {special.eta}{" "}
                        min
                      </p>
                      {why(special)}
                      <button disabled={busy} onClick={() => add(special.id)}>
                        + Add to bag
                      </button>
                    </>
                  ) : (
                    <p>
                      {special === undefined
                        ? "Checking the menu…"
                        : "No match with your current filters."}
                    </p>
                  )}
                  <button className="plain" onClick={() => explore(lane.query)}>
                    Explore {lane.query} →
                  </button>
                </div>
                <span
                  className="tour-leaf"
                  data-depth="-.28"
                  aria-hidden="true"
                />
              </div>
            </div>
          </div>
          <main>
            <Planner budget={p.budget} busy={busy} send={send} />
            <h2>Pick your mood</h2>
            <div className="tiles">
              {moods.map((v, i) => (
                <button
                  key={v}
                  onPointerMove={tilt}
                  onClick={() => explore(v)}
                  style={{
                    backgroundPosition:
                      (i % 2) * 100 + "% " + Math.floor(i / 2) * 100 + "%",
                  }}
                >
                  <span>{v}</span>
                </button>
              ))}
            </div>
            <div className="chips">
              <button
                onClick={() =>
                  send(
                    hour < 11
                      ? "dosa"
                      : hour < 16
                        ? "thali"
                        : hour < 19
                          ? "chaat"
                          : "biryani",
                  )
                }
              >
                {meal} ideas →
              </button>
              {weather?.pick && (
                <button
                  onClick={() => {
                    Time(0);
                    Rating(0);
                    explore(weather.pick);
                  }}
                >
                  {weather.temp != null ? weather.temp + "°C · " : ""}
                  {weather.reason} · {weather.pick} · ₹{weather.price}
                  {weather.temp != null ? " / Open-Meteo" : ""}
                </button>
              )}
              <button onClick={() => go("Group")}>Start a group order ↗</button>
            </div>
          </main>
        </>
      ) : null}
      {page === "Explore" && (
        <main className="explorer">
          <div className="awning">
            <div>
              {venue ? (
                <button className="light" onClick={() => selectVenue(null)}>
                  ← Food Explorer
                </button>
              ) : (
                <strong>
                  ⌖ {p.city}　/　{meal}
                </strong>
              )}
              <h2>
                {venue ? (
                  venue.name
                ) : (
                  <>
                    Food <i>Explorer</i>
                  </>
                )}
              </h2>
              {venue && (
                <strong>
                  {venue.cuisine} · ★ {venue.rating} · {venue.open_hours}
                </strong>
              )}
            </div>
          </div>
          {!venue && (
            <>
              <div className="chips">
                {["All", ...moods, "Paneer", "Thali"].map((q) => (
                  <button
                    key={q}
                    aria-pressed={search === (q === "All" ? "" : q)}
                    onClick={() => explore(q === "All" ? "" : q)}
                  >
                    {q}
                  </button>
                ))}
              </div>
              <div className="controls">
                <input
                  placeholder="Dish, restaurant or cuisine"
                  value={search}
                  onChange={(e) => Q(e.target.value)}
                />
                <select
                  onChange={(e) => Time(+e.target.value)}
                  value={timeLimit}
                >
                  <option value="0">Any ETA</option>
                  <option value="30">30 min</option>
                  <option value="45">45 min</option>
                </select>
                <button onClick={() => Rating(rating ? 0 : 4)}>
                  {rating ? "✓ " : ""}4★ & above
                </button>
                <button onClick={() => go("Profile")}>
                  {p.diet} · ₹{p.budget}
                </button>
              </div>
            </>
          )}
          {loading ? (
            <p role="status">Finding dishes…</p>
          ) : (
            <>
              {!venue && !!list.restaurants?.length && (
                <>
                  <h3>{list.restaurants.length} restaurants</h3>
                  <div className="scroll">
                    {list.restaurants.map((r) => (
                      <button key={r.id} onClick={() => selectVenue(r)}>
                        <strong>{r.name} ↗</strong>
                        <small>
                          {r.cuisine} · ★ {r.rating} · from {r.eta} min
                        </small>
                      </button>
                    ))}
                  </div>
                </>
              )}
              <div className="row">
                <h3>
                  {venue ? "Menu" : "Dishes"} · {list.items.length}
                  {list.count > list.items.length ? " of " + list.count : ""}
                </h3>
                <select
                  aria-label="Sort dishes shown"
                  value={sort}
                  onChange={(e) => setSort(e.target.value)}
                >
                  <option>Recommended</option>
                  <option>Fastest</option>
                  <option>Lowest price</option>
                  <option>Mildest</option>
                </select>
              </div>
              <div className="grid">
                {[...list.items]
                  .sort((a, b) =>
                    sort === "Fastest"
                      ? a.eta - b.eta
                      : sort === "Lowest price"
                        ? a.price - b.price
                        : sort === "Mildest"
                          ? a.spice_level - b.spice_level
                          : 0,
                  )
                  .map((i) => dish(i, () => add(i.id), "+ Add to bag"))}
              </div>
              {!list.items.length && (
                <>
                  <p>No matching dishes here with your current filters.</p>
                  <button onClick={() => explore("")}>Try all dishes</button>
                </>
              )}
            </>
          )}
        </main>
      )}
      {["Ask Genie", "Bag"].includes(page) && (
        <div
          className={
            "split " +
            (page === "Bag" ? "bag " : "") +
            (count || page === "Bag" ? "filled" : "empty")
          }
        >
          <div className="story">
            <div>
              <strong>⌖ {p.city}</strong>
              <h2>
                Ask <i>Genie</i>
              </h2>
            </div>
            <img
              src={count ? "/assets/packed.webp" : "/assets/wish.webp"}
              alt={
                count
                  ? "Genie holding your bag"
                  : "Genie flying above Chaat Chowk"
              }
            />
            <button
              disabled={busy}
              onClick={() =>
                send(
                  weather?.pick ||
                    ["dosa", "thali", "biryani", "chaat"][
                      Math.floor(Math.random() * 4)
                    ],
                )
              }
            >
              ✦ Surprise me
            </button>
          </div>
          <main className="thread">
            <div className="row">
              <div className="chips">
                <button onClick={() => go("Profile")}>
                  ₹{p.budget} budget ⌄
                </button>
                <button onClick={() => go("Profile")}>{p.diet} ⌄</button>
                {p.allergens.length > 0 && (
                  <button onClick={() => go("Profile")}>
                    No {p.allergens.join(", ")} ⌄
                  </button>
                )}
              </div>
              <button
                className="light"
                aria-pressed={voice}
                onClick={() => {
                  if (!window.speechSynthesis) {
                    E("Voice playback unavailable in this browser.");
                    return;
                  }
                  if (voice) window.speechSynthesis.cancel();
                  V(!voice);
                }}
              >
                Voice {voice ? "on" : "off"}
              </button>
            </div>
            <Planner budget={p.budget} busy={busy} send={send} />
            {status && <Tracker order={status} open={() => go("Orders")} />}
            {!chat.length && (
              <>
                <div className="hello">
                  <h2>
                    Kya mood <i>hai?</i>
                  </h2>
                  <p>
                    Tell me your craving or ask a question in your language.
                  </p>
                </div>
                <div className="chips">
                  {[
                    "Spicy veg under ₹300",
                    "Jain lunch",
                    "My usual",
                    "For me",
                    "Dosa jaisa kuch",
                    "Search web masala dosa",
                    "Aaj ka mausam?",
                  ].map((t) => (
                    <button key={t} onClick={() => send(t)}>
                      {t}
                    </button>
                  ))}
                </div>
              </>
            )}
            {chat.map((x, i) => {
              const old = chat[i - 1]?.old;
              const replacement =
                old &&
                x.preview?.items.find(
                  (d) =>
                    chat[i - 1].choices?.some((o) => o.id === d.id) &&
                    d.id !== old.id,
                );
              const savings = replacement
                ? (old.price - replacement.price) * chat[i - 1].quantity
                : 0;
              return (
                <article key={i} className="turn">
                  <div className="ask">{x.user}</div>
                  {x.tools.length > 0 && (
                    <details>
                      <summary>
                        {x.tools.length} tool{" "}
                        {x.tools.length === 1 ? "call" : "calls"} ·{" "}
                        {x.model === "local" ? "Genie" : x.model || "Working…"}
                      </summary>
                      <ol className="trace">
                        {x.tools.map((tool, j) => (
                          <li key={j}>{tool.replaceAll("_", " ")}</li>
                        ))}
                      </ol>
                    </details>
                  )}
                  <div
                    className={
                      "reply" +
                      (x.text.length > 170 || x.sources ? " prose" : "")
                    }
                  >
                    {mascot}
                    <h3>
                      {x.text ||
                        (busy && i === chat.length - 1 ? (
                          <span className="typing" role="status">
                            Checking
                            <i />
                            <i />
                            <i />
                          </span>
                        ) : (
                          "Please try again."
                        ))}
                    </h3>
                  </div>
                  {x.taste_reason && x.choices?.length > 0 && (
                    <p className="tasteWhy">♥ {x.taste_reason}</p>
                  )}
                  {x.sources?.length > 0 && (
                    <div className="webSources">
                      <strong>
                        {x.lookup === "news"
                          ? "Headlines"
                          : x.lookup === "weather"
                            ? "Current weather"
                            : "Wikipedia"}{" "}
                        · Sources
                      </strong>
                      {x.sources.map((source, n) => (
                        <a
                          href={source.url}
                          key={n}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          {source.title} <span aria-hidden="true">↗</span>
                        </a>
                      ))}
                    </div>
                  )}
                  {x.old && (
                    <p>
                      Current · {x.old.name} · ₹{x.old.price * x.quantity} ·{" "}
                      {x.old.eta} min
                    </p>
                  )}
                  {x.plan && i === chat.length - 1 && (
                    <div className="combo">
                      <h3>Budget Optimizer</h3>
                      <p>
                        {x.plan.message} · {x.plan.eta} min
                      </p>
                      {x.plan.items.map((d) => (
                        <div key={d.id} className="planLine">
                          <Plate name={d.name} />
                          <strong>
                            {d.quantity} × {d.name}
                          </strong>
                          <br />
                          {d.restaurant} · ₹{d.price * d.quantity}
                          {why(d, d.quantity, x)}
                        </div>
                      ))}
                      <p>
                        Already in bag ₹{x.plan.bag_total} · New items ₹
                        {x.plan.total - x.plan.bag_total}
                      </p>
                      <div className="row">
                        <b>Total ₹{x.plan.total}</b>
                        <strong>₹{x.plan.remaining} left</strong>
                      </div>
                      <p>
                        Maximises variety within ₹{x.plan.budget}. Plan valid
                        for 5 minutes.
                      </p>
                      <button
                        disabled={busy}
                        onClick={() => send("Add plan", x.plan.plan_id)}
                      >
                        Add plan &amp; review →
                      </button>
                    </div>
                  )}
                  {x.choices && i === chat.length - 1 && (
                    <div className="grid">
                      {x.choices.map((d, j) =>
                        dish(
                          d,
                          () =>
                            i === chat.length - 1 &&
                            send(["first", "second", "third"][j]),
                          i !== chat.length - 1
                            ? "Previous suggestion"
                            : x.old
                              ? "Swap · ₹" +
                                (d.price - x.old.price) * x.quantity +
                                " / " +
                                (d.eta - x.old.eta) +
                                " min"
                              : "+ Add",
                          x.quantity,
                          x,
                        ),
                      )}
                    </div>
                  )}
                  {replacement &&
                    !x.preview.items.some((d) => d.id === old.id) && (
                      <>
                        <div className="compare">
                          {[old, replacement].map((d, k) => (
                            <div key={d.id}>
                              <Plate name={d.name} />
                              <small>{k ? "Now" : "Before"}</small>
                              <h3>{d.name}</h3>₹{d.price} each · Spice{" "}
                              {d.spice_level}/5
                            </div>
                          ))}
                        </div>
                        {savings > 0 && (
                          <strong>₹{savings} saved on this swap</strong>
                        )}
                      </>
                    )}
                  {x.preview && (
                    <div>
                      <p>
                        {x.preview.items
                          .map((d) => d.name + " × " + d.quantity)
                          .join(", ")}
                      </p>
                      {i === chat.length - 1 && (
                        <>
                          <button disabled={busy} onClick={() => send("yes")}>
                            Yes, confirm ₹{x.preview.total}
                          </button>{" "}
                          <button className="light" onClick={() => send("no")}>
                            No
                          </button>
                        </>
                      )}
                    </div>
                  )}
                </article>
              );
            })}
            <div style={{ scrollMarginBottom: 190 }} ref={bottom}></div>
            <footer>
              {chat.at(-1)?.choices?.length > 0 && !busy && (
                <div className="chips refinements">
                  {["Less spicy", "Fastest one", "More options"].map((t) => (
                    <button key={t} onClick={() => send(t)}>
                      {t}
                    </button>
                  ))}
                </div>
              )}
              {count > 0 && page === "Ask Genie" && (
                <button
                  className="miniBag"
                  onClick={() => {
                    go("Bag");
                    window.scrollTo(0, 0);
                  }}
                >
                  View bag · {count} {count === 1 ? "item" : "items"}{" "}
                  <strong>₹{bag.total} →</strong>
                </button>
              )}
              {prompt}
            </footer>
          </main>
          {(count > 0 || page === "Bag") && cart}
        </div>
      )}
      {page === "Orders" && (
        <main>
          <h2>Your orders</h2>
          <CravingDNA orders={orders} explore={explore} />
          {!orders.length && <p>No orders yet.</p>}
          {orders.map((o) => (
            <section key={o.order_id}>
              <small>{o.order_id}</small>
              <Tracker order={o} />
              {o.items.map((i) => (
                <p key={i.id}>
                  {i.name} × {i.quantity}
                </p>
              ))}
              {["PLACED", "ACCEPTED"].includes(o.status) && (
                <button
                  onClick={async () => {
                    await tool("cancel_order", { order_id: o.order_id });
                    O(await api("orders"));
                  }}
                >
                  Cancel order
                </button>
              )}
            </section>
          ))}
        </main>
      )}
      {page === "Profile" && (
        <main className="grid">
          <form
            className="panel"
            onSubmit={(e) => {
              e.preventDefault();
              let a = Object.fromEntries(new FormData(e.currentTarget));
              profile({
                ...a,
                allergens: String(a.allergens).split(","),
                lat: a.lat || null,
                lng: a.lng || null,
              });
            }}
          >
            <h2>Your taste</h2>
            <label>
              City
              <select name="city" defaultValue={p.city}>
                {h.cities.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
            <label>
              Diet
              <select name="diet" defaultValue={p.diet}>
                {["veg", "jain", "eggetarian", "nonveg"].map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
            <label>
              Budget ₹
              <input
                type="number"
                min={1}
                name="budget"
                defaultValue={p.budget}
                required
              />
            </label>
            <label>
              Allergens, comma separated
              <input
                name="allergens"
                defaultValue={p.allergens.join(", ")}
                placeholder="peanut, dairy, soy"
              />
            </label>
            <small>peanut, tree_nut, gluten, shellfish, egg, dairy, soy</small>
            <label>
              Address
              <input name="address" defaultValue={p.address} />
            </label>
            <small>
              Optional coordinates for ETA. Defaults to city centre estimate.
            </small>
            <div className="controls">
              {["lat", "lng"].map((k) => (
                <input
                  key={k}
                  name={k}
                  type="number"
                  step="any"
                  placeholder={k}
                  defaultValue={p[k]}
                />
              ))}
            </div>
            <p>
              Saving removes incompatible dishes, reduces quantities to fit your
              budget and clears pending approvals.
            </p>
            <button>Save profile</button>
          </form>
          {taste && (
            <section className="panel memoryPanel">
              <h2>
                Taste <i>memory</i>
              </h2>
              <p>
                Tap ♡ on a dish to save it. Ask “For me” to find favourites and
                similar meals.
              </p>
              <div className="chips">
                {taste.favourites.map((name: string) => (
                  <button
                    key={name}
                    disabled={savingTaste}
                    aria-label={"Remove favourite " + name}
                    onClick={() => updateTaste({ action: "remove", name })}
                  >
                    {name} ×
                  </button>
                ))}
              </div>
              <label>
                Preferred spice
                <select
                  value={taste.spice}
                  disabled={savingTaste}
                  onChange={(e) =>
                    updateTaste({ action: "spice", spice: e.target.value })
                  }
                >
                  <option value="any">No preference</option>
                  <option value="mild">Mild</option>
                  <option value="medium">Medium</option>
                  <option value="hot">Hot</option>
                </select>
              </label>
              <p>Recent picks</p>
              {Object.keys(taste.recent).length ? (
                Object.entries(taste.recent).map(([dish, n]) => (
                  <div className="row" key={dish}>
                    <span>{dish}</span>
                    <b>× {String(n)}</b>
                  </div>
                ))
              ) : (
                <small>No recent picks yet.</small>
              )}
              <p>
                <button
                  disabled={savingTaste || busy}
                  onClick={() => send("For me")}
                >
                  Find my picks
                </button>
              </p>
              <small>
                Clearing resets saved tastes and excludes earlier orders from
                “For me”. Your order history and “My usual” stay available.
              </small>
              <p>
                <button
                  className="light"
                  disabled={savingTaste}
                  onClick={() => {
                    if (
                      window.confirm(
                        "Clear favourites, spice preference and past signals for For me?",
                      )
                    )
                      updateTaste({ action: "clear" });
                  }}
                >
                  Clear taste memory
                </button>
              </p>
            </section>
          )}
          <div className="panel">
            <h2>{p.email ? "Account" : "Guest"}</h2>
            {p.email ? (
              <p>{p.email}</p>
            ) : (
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  let a = Object.fromEntries(new FormData(e.currentTarget));
                  await api("auth/" + (e.nativeEvent as any).submitter.value, {
                    ...a,
                    profile: p,
                  });
                  location.reload();
                }}
              >
                <label>
                  Email
                  <input name="email" type="email" required />
                </label>
                <label>
                  Password
                  <input
                    name="password"
                    type="password"
                    minLength={8}
                    required
                  />
                </label>
                <button value="signup">Sign up</button>{" "}
                <button value="login">Log in</button>
                <p>A new account starts with an empty bag.</p>
              </form>
            )}
            <button
              className="light"
              onClick={async () => {
                await api("auth/logout", {});

                location.reload();
              }}
            >
              {p.email ? "Log out" : "Reset guest"}
            </button>
            <h3>MCP connection</h3>
            <p>{location.origin}/mcp</p>
            <button
              onClick={async () => {
                const { token } = await api("web/mcp-token", {});
                await navigator.clipboard.writeText(token);
                E("Copied. Keep your bearer token private.");
              }}
            >
              Copy private token
            </button>
            <p>Genie · {h.agent}</p>
          </div>
        </main>
      )}
      {page === "Group" && (
        <main>
          <h2>Food Parliament</h2>
          {!room ? (
            <button
              onClick={async () => {
                let x = await api("room", {});
                location.hash = x.id;
                R(x.id);
              }}
            >
              Create group link
            </button>
          ) : (
            <>
              <p>
                Anyone with the link can see shared dishes and names. Share only
                with friends.
              </p>
              <button
                onClick={() =>
                  navigator.clipboard
                    .writeText(location.href)
                    .then(() => E("Link copied"))
                }
              >
                Copy invite
              </button>
              <button
                className="plain"
                onClick={() => {
                  location.hash = "";
                  R("");
                  G(null);
                }}
              >
                Exit group view
              </button>
              {group && (
                <div className="tracking">
                  <div className="row">
                    <strong>
                      {group.city} · {group.ready}/{group.members.length} ready
                    </strong>
                    <strong>₹{group.total}</strong>
                  </div>
                  <p>
                    Share a snapshot of your bag. Share again after edits. The
                    host reviews the final order.
                  </p>
                  <button onClick={() => explore("")}>Choose dishes →</button>
                </div>
              )}
              <div className="controls">
                <input
                  aria-label="Group display name"
                  maxLength={30}
                  value={name}
                  onChange={(e) => N(e.target.value)}
                />
                <button onClick={() => share({ add: true, name })}>
                  {mine ? "Update my picks" : "Share my bag"}
                </button>
              </div>
              {group?.members.map((m, i) => (
                <section key={i}>
                  <strong>
                    {m.name}
                    {m.mine ? " (you)" : ""} · ₹{m.total}
                  </strong>
                  <p>{m.items.join(", ")}</p>
                  {m.vote === 1 ? "Ready" : "Waiting"}
                </section>
              ))}
              {mine && (
                <div className="controls">
                  <button onClick={() => share({ vote: mine.vote ? 0 : 1 })}>
                    {mine.vote ? "Not ready" : "Vote ready"}
                  </button>
                  <button
                    className="light"
                    onClick={() => share({ remove: true })}
                  >
                    Withdraw my picks
                  </button>
                </div>
              )}
              {group?.host && (
                <button
                  disabled={!group.total}
                  onClick={() =>
                    share({ merge: true, revision: group.revision })
                  }
                >
                  Replace my bag with group picks · ₹{group.total}
                </button>
              )}
            </>
          )}
        </main>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
