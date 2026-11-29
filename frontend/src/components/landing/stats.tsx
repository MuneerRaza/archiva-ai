"use client";

import { useEffect, useRef } from "react";
import { animate, motion, useInView } from "motion/react";

import { C, Icon3D, type IconName } from "./landing-context";

const ease = [0.16, 1, 0.3, 1] as const;

const ROWS: {
  from: number;
  to: number;
  suffix: string;
  /** Shown once the count finishes, e.g. "∞". */
  final?: string;
  tag: string;
  tagColor: string;
  tileColor: string;
  icon: IconName;
  body: string;
}[] = [
  {
    from: 0,
    to: 8,
    suffix: "+",
    tag: "File Types",
    tagColor: C.orange,
    tileColor: C.purple,
    icon: "files",
    body: "PDFs, Word, Excel, CSV, plain text, code, audio, and video. Audio and video are transcribed for you.",
  },
  {
    from: 0,
    to: 100,
    suffix: "+",
    tag: "AI Models",
    tagColor: C.pink,
    tileColor: C.periwinkle,
    icon: "bulb",
    body: "Run local models through Ollama or vLLM, or hosted ones from OpenAI, Anthropic, Gemini, and Groq. More providers are on the way.",
  },
  {
    // TODO(roles): estimated from similar platforms. Update once roles ship.
    from: 0,
    to: 6,
    suffix: "",
    tag: "Access Roles",
    tagColor: C.purple,
    tileColor: C.purple,
    icon: "lock",
    body: "Owner, Admin, Editor, Contributor, Commenter, and Viewer. Decide exactly who can see and change each folder.",
  },
];

function BigNumber({ from, to, suffix, final }: { from: number; to: number; suffix: string; final?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true, amount: 0.6 });
  useEffect(() => {
    if (!inView) return;
    const controls = animate(from, to, {
      duration: 1.6,
      ease: [0.16, 1, 0.3, 1],
      onUpdate: (v) => {
        if (ref.current) ref.current.textContent = `${Math.round(v)}${suffix}`;
      },
      onComplete: () => {
        if (final && ref.current) ref.current.textContent = final;
      },
    });
    return () => controls.stop();
  }, [inView, from, to, suffix, final]);
  return (
    <span ref={ref} className="tabular-nums">
      {from}
      {suffix}
    </span>
  );
}

export function Stats() {
  return (
    <section className="bg-white px-5 py-16 sm:px-8" aria-label="Archiva in numbers">
      <div className="mx-auto max-w-[1200px]">
        {ROWS.map((r, i) => (
          <motion.div
            key={r.tag}
            initial={{ opacity: 0, y: 60 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.4 }}
            transition={{ duration: 0.8, ease }}
            className="grid items-center gap-6 border-b border-[#EDEDEF] py-10 md:grid-cols-[200px_1fr_280px] md:gap-12"
          >
            <div
              className="group flex h-[170px] w-full items-center justify-center overflow-hidden rounded-2xl md:w-[200px]"
              style={{ backgroundColor: r.tileColor }}
            >
              <Icon3D
                name={r.icon}
                className="h-auto w-[140px] -rotate-6 drop-shadow-[0_20px_30px_rgba(20,0,80,0.45)] transition-transform duration-500 group-hover:rotate-0 group-hover:scale-110"
              />
            </div>

            <div className="relative">
              <motion.span
                className="absolute -top-2 left-[0.4em] z-10 rounded-md px-3 py-1 text-[13px] text-white md:left-[1.2em]"
                style={{ backgroundColor: r.tagColor }}
                initial={{ opacity: 0, scale: 0.4, rotate: 0 }}
                whileInView={{ opacity: 1, scale: 1, rotate: -8 }}
                viewport={{ once: true }}
                transition={{ type: "spring", stiffness: 260, damping: 14, delay: 0.4 + i * 0.05 }}
              >
                {r.tag}
              </motion.span>
              <p className="text-[clamp(5rem,12vw,10rem)] font-light leading-none tracking-[-0.045em] text-[#111114]">
                <BigNumber from={r.from} to={r.to} suffix={r.suffix} final={r.final} />
              </p>
            </div>

            <p className="max-w-[34ch] text-[14px] leading-relaxed text-[#5B5B63]">{r.body}</p>
          </motion.div>
        ))}
      </div>
    </section>
  );
}
