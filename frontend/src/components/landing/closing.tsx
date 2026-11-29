"use client";

import Link from "next/link";
import { motion } from "motion/react";
import { Github } from "lucide-react";

import { C, Icon3D } from "./landing-context";

const FOOTER_LINKS = [
  { label: "Features", href: "#overview" },
  { label: "How It Works", href: "#how" },
  { label: "FAQ", href: "#faq" },
  { label: "Privacy", href: "https://archiva-ai.live/privacy/" },
];

export function Closing() {
  return (
    <section className="bg-white px-5 pb-10 pt-16 sm:px-8" aria-labelledby="cta-heading">
      <motion.div
        initial={{ opacity: 0, scale: 0.92, y: 60 }}
        whileInView={{ opacity: 1, scale: 1, y: 0 }}
        viewport={{ once: true, amount: 0.3 }}
        transition={{ duration: 0.9, ease: [0.16, 1, 0.3, 1] }}
        className="relative mx-auto grid min-h-[440px] max-w-[1200px] overflow-hidden rounded-[2.5rem] md:grid-cols-2"
        style={{ backgroundColor: C.periwinkle }}
      >
        <div className="relative z-10 flex flex-col items-center justify-center px-8 py-16 text-center">
          <h2
            id="cta-heading"
            className="text-[clamp(2.2rem,4vw,3.25rem)] font-normal leading-[1.08] tracking-[-0.02em] text-white"
          >
            Stop Filing.
            <br />
            Start Asking.
          </h2>
          <Link
            href="/signup"
            className="mt-8 inline-flex h-10 items-center rounded-lg border border-white/70 px-6 text-sm text-white transition-[background-color,color,transform] hover:bg-white hover:text-[#111114] active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
          >
            Get Started
          </Link>
        </div>

        {/* Floating 3D cluster */}
        <div className="relative min-h-[300px]" aria-hidden="true">
          <div className="absolute left-[18%] top-[20%] h-[46%] w-[46%] rounded-full" style={{ backgroundColor: C.purple }} />
          <div className="absolute left-[14%] top-[16%] h-4 w-4 rounded-full" style={{ backgroundColor: C.yellow }} />
          <motion.div
            className="absolute left-[24%] top-[6%] w-[62%] max-w-[360px]"
            animate={{ y: [0, -18, 0], rotate: [-4, 2, -4] }}
            transition={{ duration: 6, repeat: Infinity, ease: "easeInOut" }}
          >
            <Icon3D name="rocket" className="h-auto w-full drop-shadow-[0_30px_40px_rgba(20,0,80,0.4)]" />
          </motion.div>
          <motion.div
            className="absolute bottom-[10%] right-[10%] w-[22%]"
            animate={{ y: [0, 12, 0] }}
            transition={{ duration: 5, repeat: Infinity, ease: "easeInOut" }}
          >
            <Icon3D name="sphere" className="h-auto w-full" />
          </motion.div>
        </div>
      </motion.div>
    </section>
  );
}

export function Footer() {
  return (
    <footer className="bg-white px-5 pb-12 pt-6 sm:px-8">
      <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-6">
        <nav aria-label="Footer" className="flex flex-1 flex-wrap justify-between gap-6 text-[14px] text-[#111114] md:max-w-[720px]">
          {FOOTER_LINKS.map((l) => (
            <a key={l.label} href={l.href} className="rounded hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4A12D0]">
              {l.label}
            </a>
          ))}
        </nav>
        <a
          href="https://github.com/MuneerRaza/archiva-ai"
          aria-label="Archiva on GitHub"
          className="rounded text-[#111114] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4A12D0]"
        >
          <Github className="h-5 w-5" aria-hidden="true" />
        </a>
      </div>
    </footer>
  );
}
