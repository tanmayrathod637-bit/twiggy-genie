import { World } from "./world";
import React, { useEffect, useRef } from "react";

const stops = ["Thali", "Market", "Chaat Chowk"];
const clamp = (v: number) => Math.max(0, Math.min(1, v));
function ease(v: number) {
  const x = clamp(v);
  return x * x * (3 - 2 * x);
}

export function Ride({ children }: { children: React.ReactNode }) {
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const track = root.current!;
    const header = document.querySelector("header")!;
    const stage = track.querySelector<HTMLElement>(".stage")!;
    const frames = Array.from(stage.querySelectorAll<HTMLElement>(".scene"));
    const rail = stage.querySelector<HTMLElement>(".rail")!;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0,
      previous = -1,
      offset = 0,
      travel = 0;
    function draw() {
      frame = 0;
      if (motion.matches) return;
      const progress = clamp(
        (offset - track.getBoundingClientRect().top) / travel,
      );
      if (progress === previous) return;
      previous = progress;
      stage.dataset.progress = String(progress);
      const first = ease(progress / 0.42),
        second = ease((progress - 0.56) / 0.39);
      const iris = ease((progress - 0.19) / 0.21),
        next = ease((progress - 0.68) / 0.23);
      const values = {
        "--dive": first,
        "--leave": ease(progress / 0.18),
        "--arrive": iris,
        "--iris": iris * 86 + "vmax",
        "--turn": second,
        "--counter": next,
        "--open": next * 90 + "vmax",
        "--travel": progress * 100 + "%",
        "--bounce": Math.sin(progress * 96) * 2 + "px",
        "--spin": progress * 1440 + "deg",
        "--glow": Math.sin(iris * Math.PI) + Math.sin(next * Math.PI),
        "--pop": ease((progress - 0.83) / 0.15),
      };
      for (const [name, value] of Object.entries(values))
        stage.style.setProperty(name, String(value));
      const current = progress < 0.31 ? 0 : progress < 0.79 ? 1 : 2;
      if (
        rail.children[current + 1].getAttribute("aria-current") === "true" &&
        frames.every((el, i) => el.inert === (i !== current))
      )
        return;
      frames.forEach((el, i) => {
        el.inert = i !== current;
      });
      rail
        .querySelectorAll("button")
        .forEach((el, i) =>
          el.setAttribute("aria-current", String(i === current)),
        );
    }
    function scroll() {
      if (!frame) frame = requestAnimationFrame(draw);
    }
    function measure() {
      previous = -1;
      if (motion.matches) {
        frames.forEach((el) => (el.inert = false));
        return;
      }
      stage.style.setProperty("--bar", header.offsetHeight + "px");
      offset = Math.min(
        header.offsetHeight,
        window.innerHeight - stage.offsetHeight,
      );
      stage.style.top = offset + "px";
      travel = Math.max(1, track.offsetHeight - stage.offsetHeight);
      draw();
    }
    function jump(event: MouseEvent) {
      const target = (event.target as Element).closest<HTMLElement>(
        "[data-stop]",
      );
      if (!target) return;
      const stop = Number(target.dataset.stop);
      if (motion.matches) {
        frames[stop].scrollIntoView();
        return;
      }
      window.scrollTo({
        top:
          stop === 0
            ? 0
            : scrollY +
              track.getBoundingClientRect().top -
              offset +
              (travel * stop) / 2,
        behavior: "smooth",
      });
    }
    const observer = new ResizeObserver(measure);
    observer.observe(stage);
    observer.observe(header);
    track.addEventListener("click", jump);
    motion.addEventListener("change", measure);
    window.addEventListener("scroll", scroll, { passive: true });
    window.addEventListener("resize", measure);
    measure();
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      track.removeEventListener("click", jump);
      motion.removeEventListener("change", measure);
      window.removeEventListener("scroll", scroll);
      window.removeEventListener("resize", measure);
    };
  }, []);
  return (
    <div ref={root} className="ride">
      <div className="stage">
        <World />
        {children}
        <div className="sparks" aria-hidden="true">
          {Array.from({ length: 18 }, (_, i) => (
            <i
              key={i}
              style={{
                rotate: i * 20 + "deg",
                animationDelay: -(i % 6) * 0.13 + "s",
              }}
            >
              ✦
            </i>
          ))}
        </div>
        <div className="rail">
          <div className="road">
            <svg className="auto" viewBox="0 0 104 72" aria-hidden="true">
              <g stroke="#501033" strokeWidth="3" strokeLinejoin="round">
                <path
                  fill="#ffa900"
                  d="M8 50V19Q8 6 22 6H62Q72 6 76 17L87 41L94 45V57H8Z"
                />
                <path
                  fill="#6e183e"
                  d="M8 21V16Q9 6 21 6H64Q72 6 75 15H35V42H8Z"
                />
                <path fill="#fff6d5" d="M42 15H58V42H42ZM65 15H74L84 38H65Z" />
                <path fill="#91ca49" d="M8 39H37L47 46H75L81 40H90L96 57H8Z" />
                <path stroke="#fff5bd" d="M14 49H33M55 52H70" />
                <path fill="#ffb100" d="M75 55Q88 41 100 55Z" />
                <circle fill="#fffdd6" cx="91" cy="43" r="5" />
                {[24, 86].map((x) => (
                  <g key={x} className="wheel">
                    <circle fill="#571336" cx={x} cy="59" r="10" />
                    <circle fill="#ffbd35" cx={x} cy="59" r="6" />
                    <path stroke="white" d={"M" + x + " 55v8"} />
                  </g>
                ))}
              </g>
            </svg>
          </div>
          {stops.map((s, i) => (
            <button key={s} data-stop={i}>
              {s}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
