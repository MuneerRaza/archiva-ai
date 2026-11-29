"use client";

import { createContext, useContext, useState, type ReactNode } from "react";
import Image from "next/image";
import { MotionConfig } from "motion/react";

export type IconName =
  | "folder"
  | "folder-new"
  | "file-text"
  | "files"
  | "chat"
  | "chat-text"
  | "search"
  | "lock"
  | "bulb"
  | "sphere"
  | "magic"
  | "notebook"
  | "chart"
  | "rocket"
  | "tick"
  | "flash"
  | "mail"
  | "heart";

interface LandingState {
  navOnDark: boolean;
  setNavOnDark: (value: boolean) => void;
}

const LandingContext = createContext<LandingState | null>(null);

/*
 * Landing-page palette, taken from the reference design.
 * Kept here so every section uses the exact same values.
 */
export const C = {
  ink: "#111114",
  purple: "#4A12D0",
  pink: "#F25BA8",
  yellow: "#FAD935",
  orange: "#F5782C",
  periwinkle: "#7A82E8",
  soft: "#F5F5F6",
  muted: "#5B5B63",
} as const;

export function LandingProvider({ children }: { children: ReactNode }) {
  const [navOnDark, setNavOnDark] = useState(false);

  // The landing page is motion-led by design, so it animates even when the
  // OS "reduce motion" setting is on. Revisit before public launch.
  return (
    <MotionConfig reducedMotion="never">
      <LandingContext.Provider value={{ navOnDark, setNavOnDark }}>
        {children}
      </LandingContext.Provider>
    </MotionConfig>
  );
}

export function useLanding(): LandingState {
  const ctx = useContext(LandingContext);
  if (!ctx) throw new Error("useLanding must be used inside LandingProvider");
  return ctx;
}

/** A CC0 3D icon from 3dicons.co (color style). */
export function Icon3D({
  name,
  className,
  priority = false,
}: {
  name: IconName;
  className?: string;
  priority?: boolean;
}) {
  return (
    <Image
      src={`/landing/3d/${name}.png`}
      alt=""
      width={400}
      height={400}
      priority={priority}
      draggable={false}
      className={`pointer-events-none select-none ${className ?? ""}`}
    />
  );
}
