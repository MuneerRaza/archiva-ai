"use client";

import { motion } from "motion/react";
import { ArrowRight } from "lucide-react";

import { C, Icon3D, type IconName } from "./landing-context";

const ease = [0.16, 1, 0.3, 1] as const;

const STEPS: { title: string; label: string; color: string; icon: IconName; raised?: boolean }[] = [
  { title: "Drop In Every File, In Any Format", label: "Upload", color: C.orange, icon: "folder-new" },
  { title: "Archiva Sorts, Tags, and Summarizes", label: "Auto-Organize", color: C.pink, icon: "magic", raised: true },
  { title: "Ask Questions, Get Clear Answers", label: "Ask & Answer", color: C.purple, icon: "chat-text" },
];

export function HowItWorks() {
  return (
    <section id="how" className="overflow-x-clip bg-white px-5 py-28 sm:px-8">
      <div className="relative mx-auto max-w-[1100px]">
        {/* Floating 3D icon, as in the reference */}
        <motion.div
          className="absolute -top-10 left-0 w-[86px] sm:w-[110px]"
          initial={{ opacity: 0, rotate: -30, y: 30 }}
          whileInView={{ opacity: 1, rotate: -12, y: 0 }}
          viewport={{ once: true }}
          transition={{ type: "spring", stiffness: 120, damping: 14 }}
        >
          <motion.div animate={{ y: [0, -10, 0] }} transition={{ duration: 4, repeat: Infinity, ease: "easeInOut" }}>
            <Icon3D name="mail" className="h-auto w-full" />
          </motion.div>
        </motion.div>

        <motion.h2
          initial="hidden"
          whileInView="shown"
          viewport={{ once: true, amount: 0.6 }}
          className="flex flex-wrap items-center justify-center gap-x-[0.25em] gap-y-2 pt-16 text-[clamp(3rem,9vw,7.25rem)] font-normal leading-none tracking-[-0.035em]"
        >
          <span className="overflow-hidden pb-[0.14em]">
            <motion.span
              className="inline-block"
              variants={{ hidden: { y: "105%" }, shown: { y: 0 } }}
              transition={{ duration: 0.9, ease }}
            >
              How It Works
            </motion.span>
          </span>
          {/* Yellow pill with a scrolling wordmark */}
          <motion.span
            aria-hidden="true"
            className="inline-flex h-[0.78em] w-[2.6em] origin-left items-center overflow-hidden rounded-[0.16em]"
            style={{ backgroundColor: C.yellow }}
            variants={{ hidden: { scaleX: 0 }, shown: { scaleX: 1 } }}
            transition={{ duration: 0.8, delay: 0.35, ease }}
          >
            <motion.span
              className="flex whitespace-nowrap text-[0.62em] font-bold tracking-tight text-white/75"
              animate={{ x: ["0%", "-50%"] }}
              transition={{ duration: 7, repeat: Infinity, ease: "linear" }}
            >
              {Array.from({ length: 8 }, (_, i) => (
                <span key={i} className="pr-[0.3em]">
                  archiva
                </span>
              ))}
            </motion.span>
          </motion.span>
        </motion.h2>

        <div className="mx-auto mt-24 grid max-w-[920px] items-start gap-5 md:grid-cols-3">
          {STEPS.map((s, i) => (
            <motion.article
              key={s.label}
              initial={{ opacity: 0, y: 80 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.3 }}
              transition={{ duration: 0.8, delay: i * 0.12, ease }}
              className={`group rounded-2xl bg-[#F6F6F7] p-3 pt-5 ${s.raised ? "md:-mt-10" : "md:mt-6"}`}
            >
              <h3 className="mb-10 max-w-[18ch] px-2 text-[14px] leading-snug">{s.title}</h3>
              <div
                className="relative h-[180px] rounded-xl p-4 transition-transform duration-300 group-hover:-translate-y-1.5"
                style={{ backgroundColor: s.color }}
              >
                <span className="text-[11px] text-white/80">{s.label}</span>
                <span className="absolute bottom-3 left-4 text-[72px] font-light leading-none tracking-[-0.04em] text-white tabular-nums">
                  0{i + 1}
                </span>
                <div className="absolute -top-8 right-1 w-[92px] transition-transform duration-500 group-hover:-rotate-6 group-hover:scale-110">
                  <Icon3D name={s.icon} className="h-auto w-full drop-shadow-[0_16px_20px_rgba(0,0,0,0.25)]" />
                </div>
                <ArrowRight className="absolute bottom-4 right-4 h-4 w-4 text-white" aria-hidden="true" />
              </div>
            </motion.article>
          ))}
        </div>
      </div>
    </section>
  );
}
