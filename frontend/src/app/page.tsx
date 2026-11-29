import type { Metadata } from "next";
import { Unbounded, Urbanist } from "next/font/google";

import { Closing, Footer } from "@/components/landing/closing";
import { Faq } from "@/components/landing/faq";
import { Hero } from "@/components/landing/hero";
import { HowItWorks } from "@/components/landing/how-it-works";
import { LandingProvider } from "@/components/landing/landing-context";
import { Nav } from "@/components/landing/nav";
import { Overview } from "@/components/landing/overview";
import { Questions } from "@/components/landing/questions";
import { Statement } from "@/components/landing/statement";
import { Stats } from "@/components/landing/stats";

// Closest free match to the reference design's typeface.
const urbanist = Urbanist({ subsets: ["latin"], variable: "--font-landing" });
// Chunky display face, used only for the hero headline.
const unbounded = Unbounded({ subsets: ["latin"], weight: ["800"], variable: "--font-hero" });

export const metadata: Metadata = {
  title: "Archiva: AI document management",
  description:
    "Dump all your documents in. Archiva keeps them organized and answers any question in the format you need.",
};

export default function LandingPage() {
  return (
    <div
      className={`${urbanist.variable} ${unbounded.variable} min-h-[100dvh] overflow-x-clip bg-white font-(family-name:--font-landing) text-[#111114] antialiased`}
    >
      <LandingProvider>
        <a
          href="#overview"
          className="sr-only rounded-lg bg-[#4A12D0] px-4 py-2 text-sm text-white focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50"
        >
          Skip to content
        </a>
        <Nav />
        <main>
          <Hero />
          {/* Slides up over the pinned hero, then stays above it */}
          <div className="relative z-10 -mt-[100vh] overflow-hidden rounded-t-[2.5rem] bg-white">
            <Overview />
            <HowItWorks />
            <Statement />
            <Stats />
            <Questions />
            <Faq />
            <Closing />
          </div>
        </main>
        <Footer />
      </LandingProvider>
    </div>
  );
}
