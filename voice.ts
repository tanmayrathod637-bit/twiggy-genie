import { useEffect, useRef, useState } from "react";

export const locales: Record<string, string> = {
  "en-IN": "English",
  "hi-IN": "हिन्दी / Hinglish",
  "mr-IN": "मराठी",
  "gu-IN": "ગુજરાતી",
  "ta-IN": "தமிழ்",
  "te-IN": "తెలుగు",
  "kn-IN": "ಕನ್ನಡ",
  "bn-IN": "বাংলা",
};
const scripts: [RegExp, string][] = [
  [/[\u0b80-\u0bff]/, "ta-IN"],
  [/[\u0c00-\u0c7f]/, "te-IN"],
  [/[\u0c80-\u0cff]/, "kn-IN"],
  [/[\u0980-\u09ff]/, "bn-IN"],
  [/[\u0a80-\u0aff]/, "gu-IN"],
  [/मिनिटे|तुम्ही|आहे|पाहिजे/, "mr-IN"],
  [/[\u0900-\u097f]/, "hi-IN"],
];
function spoken(text: string, selected: string) {
  const lang =
    scripts.find(([rx]) => rx.test(text))?.[1] ||
    (selected === "hi-IN" &&
    /\b(hai|kaunsa|kya|mein|chahiye|karun)\b/i.test(text)
      ? "hi-IN"
      : "en-IN");
  const currency: Record<string, string> = {
    "hi-IN": "रुपये",
    "mr-IN": "रुपये",
    "gu-IN": "રૂપિયા",
    "ta-IN": "ரூபாய்",
    "te-IN": "రూపాయలు",
    "kn-IN": "ರೂಪಾಯಿ",
    "bn-IN": "টাকা",
  };
  const clean = text
    .replace(
      /₹\s*([\d,]+)/g,
      (_, n) => n.replaceAll(",", "") + " " + (currency[lang] || "rupees"),
    )
    .replace(/\bmin\b/g, "minutes")
    .replace(/\s*·\s*/g, ", ")
    .replace(/\s+/g, " ")
    .trim();
  return { lang, clean };
}
const errors: Record<string, string> = {
  "not-allowed": "Allow microphone access in your browser, or type instead.",
  "service-not-allowed": "Speech recognition is blocked here. Try typing.",
  "no-speech": "I didn’t hear anything. Tap the mic to retry.",
  "audio-capture": "No microphone found. Check your device input.",
  "language-not-supported": "Try a different mic language on this device.",
  network: "Speech recognition lost connection. Retry or type your request.",
};
export function useVoice(
  text: string,
  setText: (s: string) => void,
  report: (s: string) => void,
  page: string,
) {
  const [locale, setLocale] = useState(() => {
    try {
      const saved = localStorage.getItem("twiggy.mic");
      if (saved && Object.hasOwn(locales, saved)) return saved;
    } catch {}
    return "en-IN";
  });
  const [listen, listening] = useState(false),
    [auto, enable] = useState(false),
    [playing, playingNow] = useState(-1),
    [note, notice] = useState("");
  const recorder = useRef<any>(null),
    active = useRef<SpeechSynthesisUtterance | null>(null),
    autoRef = useRef(false),
    sequence = useRef(0);
  function choose(value: string) {
    setLocale(value);
    try {
      localStorage.setItem("twiggy.mic", value);
    } catch {}
  }
  function stop() {
    const previous = active.current;
    active.current = null;
    if (previous) window.speechSynthesis?.cancel();
    playingNow(-1);
  }
  function toggle() {
    if (!window.speechSynthesis) {
      report("Your browser doesn’t support read-aloud.");
      return;
    }
    autoRef.current = !autoRef.current;
    enable(autoRef.current);
    if (!autoRef.current) stop();
  }
  function play(value: string, id: number) {
    const synth = window.speechSynthesis;
    if (!synth || !window.SpeechSynthesisUtterance) {
      report("Read-aloud is unavailable on this browser.");
      return;
    }
    if (recorder.current || !value) return;
    stop();
    const { lang, clean } = spoken(value, locale);
    const voices = synth.getVoices();
    const match =
      voices.find(
        (v) => v.lang.toLowerCase().replace("_", "-") === lang.toLowerCase(),
      ) ||
      voices.find((v) => v.lang.toLowerCase().startsWith(lang.slice(0, 2)));
    if (!match && voices.length && lang !== "en-IN") {
      notice(
        "No " +
          locales[lang] +
          " voice found. Install a matching device voice to listen.",
      );
      return;
    }
    notice("");
    // Read one phrase at a time so long answers can be interrupted.
    const phrases = clean.match(/.{1,165}(?:[.!?।]\s+|\s+|$)|\S+/gu) || [clean];
    function next() {
      const phrase = phrases.shift();
      if (!phrase) {
        active.current = null;
        playingNow(-1);
        return;
      }
      const u = new SpeechSynthesisUtterance(phrase);
      u.lang = lang;
      if (match) u.voice = match;
      u.rate = 0.97;
      active.current = u;
      playingNow(id);
      u.onend = () => {
        if (active.current === u) next();
      };
      u.onerror = () => {
        if (active.current === u) {
          stop();
          notice("Playback unavailable. Try another device voice.");
        }
      };
      try {
        synth.speak(u);
      } catch {
        stop();
        notice("Couldn’t play this reply.");
      }
    }
    next();
  }
  function mic() {
    if (recorder.current) {
      try {
        recorder.current.stop();
      } catch {
        recorder.current?.onend();
      }
      return;
    }
    stop();
    const Rec =
      (window as any).SpeechRecognition ||
      (window as any).webkitSpeechRecognition;
    if (!Rec) {
      report(
        "Voice input unavailable here. Use a supported browser or type instead.",
      );
      return;
    }
    try {
      const rec = new Rec();
      recorder.current = rec;
      rec.lang = locale;
      rec.interimResults = true;
      rec.continuous = false;
      const draft = text.trim();
      rec.originalDraft = text;
      let final = "",
        failed = false;
      notice("Listening in " + locales[locale] + "…");
      listening(true);
      rec.onresult = (event: any) => {
        if (recorder.current !== rec || failed) return;
        const items = Array.from(event.results) as any[];
        const transcript = (xs: any[]) =>
          xs
            .map((r) => r[0].transcript.trim())
            .join(" ")
            .trim();
        final = transcript(items.filter((r) => r.isFinal));
        setText([draft, transcript(items)].filter(Boolean).join(" "));
      };
      rec.onerror = (ev: any) => {
        if (recorder.current !== rec) return;
        failed = true;
        notice(
          errors[ev.error] ||
            "Couldn’t finish dictation. Tap the mic to retry.",
        );
        rec.onend();
      };
      rec.onend = () => {
        if (recorder.current !== rec) return;
        recorder.current = null;
        listening(false);
        setText([draft, failed ? "" : final].filter(Boolean).join(" ").trim());
        if (!failed)
          notice(
            final
              ? "Check the words and price, then tap Send."
              : "No final transcript. Tap the mic to retry.",
          );
      };
      rec.start();
    } catch {
      recorder.current = null;
      listening(false);
      notice("Microphone unavailable. Type your request instead.");
    }
  }
  useEffect(() => {
    window.speechSynthesis?.getVoices();
    return () => {
      const rec = recorder.current;
      recorder.current = null;
      if (rec) {
        setText(rec.originalDraft);
        rec.abort();
      }
      if (page === "Ask Genie") sequence.current++;
      listening(false);
      notice("");
      stop();
    };
  }, [page]);
  function beforeSend() {
    stop();
    notice("");
    return ++sequence.current;
  }
  function readReply(value: string, id: number, request: number) {
    if (request === sequence.current && autoRef.current) play(value, id);
  }
  return {
    locale,
    choose,
    listen,
    recorder,
    mic,
    auto,
    toggle,
    playing,
    stop,
    play,
    note,
    beforeSend,
    readReply,
  };
}
