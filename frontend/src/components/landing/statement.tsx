"use client";

import { motion } from "motion/react";

import { Icon3D, type IconName } from "./landing-context";

type Token = string | { icon: IconName };

const TOKENS: Token[] = [
  ..."Archiva Reads Every File".split(" "),
  { icon: "file-text" },
  ..."You Upload, Keeps It All Neatly Organized, and Answers Any Question".split(" "),
  { icon: "chat" },
  ..."With a Summary, a Table, or a Checklist".split(" "),
  { icon: "tick" },
];

const ease = [0.16, 1, 0.3, 1] as const;

/** Big statement that rises in word by word, with inline 3D icons. */
export function Statement() {
  const plain = TOKENS.filter((t): t is string => typeof t === "string").join(" ");

  return (
    <section className="bg-white px-5 py-28 sm:px-8">
      <motion.p
        aria-label={plain}
        className="mx-auto max-w-[1000px] text-center text-[clamp(1.9rem,4.2vw,3.5rem)] font-normal leading-[1.18] tracking-[-0.02em]"
        initial="hidden"
        whileInView="shown"
        viewport={{ once: true, amount: 0.4 }}
        transition={{ staggerChildren: 0.035 }}
      >
        {TOKENS.map((t, i) =>
          typeof t === "string" ? (
            <span key={i} aria-hidden="true" className="inline-block overflow-hidden pb-[0.08em] align-bottom">
              <motion.span
                className="inline-block"
                variants={{ hidden: { y: "105%" }, shown: { y: 0 } }}
                transition={{ duration: 0.7, ease }}
              >
                {t}&nbsp;
              </motion.span>
            </span>
          ) : (
            <motion.span
              key={i}
              aria-hidden="true"
              className="mr-[0.25em] inline-block w-[1.15em] align-middle"
              variants={{ hidden: { scale: 0, rotate: -40 }, shown: { scale: 1, rotate: 0 } }}
              transition={{ type: "spring", stiffness: 220, damping: 14 }}
            >
              <Icon3D name={t.icon} className="h-auto w-full" />
            </motion.span>
          ),
        )}
      </motion.p>
    </section>
  );
}
