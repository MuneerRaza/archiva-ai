"use client";

import { useRef } from "react";
import Link from "next/link";
import {
  motion,
  useMotionValueEvent,
  useScroll,
  useTransform,
  type MotionValue,
} from "motion/react";

import { Icon3D, useLanding, type IconName } from "./landing-context";

/*
 * Scroll story, pinned for the height of the section:
 *   0.00-0.30  tilted card stack straightens and grows to fill the screen
 *   0.30-0.80  camera zooms into the 3D scene
 *   0.64-1.00  the next (white) section slides up over it
 */

interface FloatingIcon {
  name: IconName;
  left: string;
  top: string;
  width: string;
  rotate: number;
  depth: number; // how far it drifts during the zoom, for parallax
  bob: number; // idle float duration (s)
}

const SCENE: FloatingIcon[] = [
  { name: "sphere", left: "13%", top: "34%", width: "17vw", rotate: 0, depth: 0.6, bob: 6 },
  { name: "folder", left: "57%", top: "14%", width: "21vw", rotate: 10, depth: 1, bob: 5 },
  { name: "file-text", left: "36%", top: "56%", width: "15vw", rotate: -14, depth: 1.3, bob: 5.5 },
  { name: "search", left: "76%", top: "56%", width: "12vw", rotate: 12, depth: 1.1, bob: 6.5 },
  { name: "chat-text", left: "33%", top: "10%", width: "9vw", rotate: -8, depth: 0.8, bob: 4.5 },
  { name: "bulb", left: "86%", top: "16%", width: "7vw", rotate: 14, depth: 0.7, bob: 5 },
  { name: "lock", left: "6%", top: "70%", width: "7vw", rotate: -12, depth: 0.9, bob: 6 },
];

function SceneIcon({ icon, progress }: { icon: FloatingIcon; progress: MotionValue<number> }) {
  const y = useTransform(progress, [0.3, 0.8], [0, -90 * icon.depth]);
  return (
    <motion.div
      className="absolute"
      style={{ left: icon.left, top: icon.top, width: icon.width, y }}
    >
      <motion.div
        animate={{ y: [0, -14, 0], rotate: [icon.rotate, icon.rotate + 4, icon.rotate] }}
        transition={{ duration: icon.bob, repeat: Infinity, ease: "easeInOut" }}
      >
        <Icon3D name={icon.name} className="h-auto w-full drop-shadow-[0_30px_40px_rgba(20,0,80,0.45)]" priority />
      </motion.div>
    </motion.div>
  );
}

function Scene({ progress }: { progress: MotionValue<number> }) {
  const scale = useTransform(progress, [0.3, 0.8], [1, 1.9]);
  return (
    <motion.div className="absolute inset-0 origin-[45%_45%]" style={{ scale }}>
      {/* Orbit rings around the sphere */}
      {["30vw", "40vw", "21vw"].map((size, i) => (
        <div
          key={size}
          className="absolute rounded-full border border-white/25"
          style={{
            width: size,
            height: size,
            left: `calc(21.5% - ${size} / 2)`,
            top: `calc(52% - ${size} / 2)`,
            transform: i === 1 ? "rotate(-20deg) scaleY(0.8)" : undefined,
          }}
        />
      ))}
      {/* Small accents */}
      <div className="absolute left-[69%] top-[42%] h-[1.3vw] w-[1.3vw] rounded-full bg-[#FAD935]" />
      <div className="absolute left-[9%] top-[60%] h-[1.6vw] w-[3vw] rounded-[50%] border border-white/40" />
      <div className="absolute left-[14%] top-[66%] h-[1vw] w-[1.8vw] rounded-[50%] border border-white/40" />
      <svg
        aria-hidden="true"
        className="absolute inset-0 h-full w-full"
        viewBox="0 0 100 100"
        preserveAspectRatio="none"
      >
        <path d="M30 32 C 45 40, 52 46, 62 44" stroke="white" strokeOpacity="0.35" strokeWidth="0.15" fill="none" />
        <path d="M70 70 C 80 66, 88 72, 96 64" stroke="white" strokeOpacity="0.3" strokeWidth="0.15" fill="none" />
        <path d="M5 20 C 12 14, 20 16, 26 10" stroke="white" strokeOpacity="0.3" strokeWidth="0.15" fill="none" />
      </svg>

      {SCENE.map((icon) => (
        <SceneIcon key={icon.name} icon={icon} progress={progress} />
      ))}
    </motion.div>
  );
}

const HEADLINE = [
  ["Dump", "It", "All."],
  ["Ask", "Anything."],
];

export function Hero() {
  const ref = useRef<HTMLElement>(null);
  const { setNavOnDark } = useLanding();
  const { scrollYProgress: p } = useScroll({ target: ref, offset: ["start start", "end end"] });

  // Headline + buttons drift up and fade as the card rises.
  const titleOpacity = useTransform(p, [0, 0.13], [1, 0]);
  const titleY = useTransform(p, [0, 0.16], [0, -120]);

  // Front (purple) card: tilted and small -> straight and full screen.
  const cardScale = useTransform(p, [0, 0.3], [0.8, 1]);
  const cardY = useTransform(p, [0, 0.3], ["56vh", "0vh"]);
  const cardRotate = useTransform(p, [0, 0.3], [-4, 0]);
  const cardRadius = useTransform(p, [0, 0.3], [44, 0]);

  // Back cards fall away.
  const pinkY = useTransform(p, [0, 0.24], ["53vh", "100vh"]);
  const yellowY = useTransform(p, [0, 0.24], ["50vh", "100vh"]);
  const backOpacity = useTransform(p, [0.1, 0.24], [1, 0]);

  useMotionValueEvent(p, "change", (v) => setNavOnDark(v > 0.25 && v < 0.97));

  return (
    <section ref={ref} className="relative h-[380vh]" aria-label="Introduction">
      <div className="sticky top-0 h-[100dvh] overflow-hidden">
        <motion.div
          style={{ opacity: titleOpacity, y: titleY }}
          className="absolute inset-x-0 top-[16vh] flex flex-col items-center px-5 text-center"
        >
          <h1
            aria-label="Dump It All. Ask Anything."
            className="font-(family-name:--font-hero) text-[clamp(2.4rem,5.6vw,5rem)] font-extrabold leading-[1.05] tracking-[-0.04em] text-[#111114]"
          >
            {HEADLINE.map((line, li) => (
              <span key={li} className="block" aria-hidden="true">
                {line.map((word, wi) => (
                  <motion.span
                    key={word}
                    className="inline-block pr-[0.22em] last:pr-0"
                    initial={{ opacity: 0, y: 40, scale: 0.6, rotate: wi % 2 ? 6 : -6 }}
                    animate={{ opacity: 1, y: 0, scale: 1, rotate: 0 }}
                    transition={{ type: "spring", stiffness: 260, damping: 14, delay: 0.1 + (li * 3 + wi) * 0.08 }}
                  >
                    {word}
                  </motion.span>
                ))}
              </span>
            ))}
          </h1>
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.8, delay: 0.55, ease: [0.16, 1, 0.3, 1] }}
            className="mt-7 flex flex-wrap justify-center gap-3"
          >
            <Link
              href="/signup"
              className="inline-flex h-11 items-center rounded-lg bg-[#4A12D0] px-6 text-sm font-medium text-white transition-[background-color,transform] hover:bg-[#3C0BB0] active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4A12D0] focus-visible:ring-offset-2"
            >
              Get Started
            </Link>
            <a
              href="https://github.com/MuneerRaza/archiva-ai"
              className="inline-flex h-11 items-center rounded-lg border border-[#E4E4E7] bg-white px-6 text-sm text-[#111114] transition-[border-color,transform] hover:border-[#111114] active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4A12D0] focus-visible:ring-offset-2"
            >
              View on GitHub
            </a>
          </motion.div>
        </motion.div>

        {/* Card stack */}
        <motion.div
          aria-hidden="true"
          className="absolute inset-0 rounded-[44px] bg-[#FAD935]"
          style={{ y: yellowY, scale: 0.8, rotate: -1, x: "-1.5vw", opacity: backOpacity }}
        />
        <motion.div
          aria-hidden="true"
          className="absolute inset-0 rounded-[44px] bg-[#F25BA8]"
          style={{ y: pinkY, scale: 0.8, rotate: -2.5, x: "-0.8vw", opacity: backOpacity }}
        />
        <motion.div
          className="absolute inset-0 overflow-hidden bg-[#4A12D0]"
          style={{ y: cardY, scale: cardScale, rotate: cardRotate, borderRadius: cardRadius }}
        >
          <Scene progress={p} />
        </motion.div>
      </div>
    </section>
  );
}
