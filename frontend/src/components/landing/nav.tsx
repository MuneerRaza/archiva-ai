"use client";

import Link from "next/link";

import { LogoIcon } from "@/components/logo";
import { useLanding } from "./landing-context";

const LINKS = [
  { label: "Features", href: "#overview" },
  { label: "How It Works", href: "#how" },
  { label: "FAQ", href: "#faq" },
  { label: "GitHub", href: "https://github.com/MuneerRaza/archiva-ai" },
];

/** Fixed nav. Its center pill and wordmark recolor while the purple hero fills the screen. */
export function Nav() {
  const { navOnDark } = useLanding();

  return (
    <header className="fixed inset-x-0 top-0 z-40">
      <nav
        aria-label="Main"
        className="mx-auto flex h-[72px] max-w-[1200px] items-center justify-between px-5 sm:px-8"
      >
        <Link
          href="/"
          className="flex items-center gap-2 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4A12D0]"
        >
          <LogoIcon className="h-7 w-7" />
          <span
            translate="no"
            className={`text-[22px] font-bold tracking-tight transition-colors duration-300 ${
              navOnDark ? "text-[#F25BA8]" : "text-[#111114]"
            }`}
          >
            archiva
          </span>
        </Link>

        <div
          className={`hidden h-10 items-center rounded-lg px-1.5 transition-colors duration-300 md:flex ${
            navOnDark ? "bg-white" : "bg-[#F4F4F5]"
          }`}
        >
          {LINKS.map((l) => (
            <a
              key={l.label}
              href={l.href}
              className="rounded-md px-4 py-1.5 text-[13px] text-[#111114] transition-colors hover:bg-black/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4A12D0]"
            >
              {l.label}
            </a>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <Link
            href="/login"
            className={`rounded-md px-3 py-2 text-[13px] transition-colors duration-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4A12D0] ${
              navOnDark ? "text-white" : "text-[#111114]"
            }`}
          >
            Log In
          </Link>
          <Link
            href="/signup"
            className={`inline-flex h-9 items-center rounded-lg px-4 text-[13px] font-medium transition-[background-color,color,transform] duration-300 active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4A12D0] ${
              navOnDark ? "bg-white text-[#111114]" : "bg-[#111114] text-white"
            }`}
          >
            Get Started
          </Link>
        </div>
      </nav>
    </header>
  );
}
