"use client";

import { useEffect, useRef, useState } from "react";
import { animate, AnimatePresence, motion, useInView } from "motion/react";
import { Check, Folder, Search } from "lucide-react";

import { C } from "./landing-context";

/*
 * "Ask Anything. Get It Your Way." Two cards that play together in three steps:
 *   0  a PDF uploads, gets read, summarized, and tagged
 *   1  audio, video, and a spreadsheet upload together, then get asked about
 *   2  a question searches the workspace and builds a chart
 * The right card is the workspace, updating in step with the left card.
 * Everything shown is example data.
 */

const STEP_MS = 5200;
const SEGMENT_COLORS = [C.purple, C.pink, C.yellow];
const ease = [0.16, 1, 0.3, 1] as const;

/* ── Shared bits ────────────────────────────────────────────────── */

type FileKind = "PDF" | "DOCX" | "MP3" | "MP4" | "XLSX" | "CSV";

const KIND_STYLE: Record<FileKind, { bg: string; fg: string }> = {
  PDF: { bg: C.orange, fg: "#fff" },
  DOCX: { bg: C.purple, fg: "#fff" },
  MP3: { bg: C.pink, fg: "#fff" },
  MP4: { bg: C.periwinkle, fg: "#fff" },
  XLSX: { bg: C.yellow, fg: C.ink },
  CSV: { bg: C.yellow, fg: C.ink },
};

function KindBadge({ kind, size = "md" }: { kind: FileKind; size?: "sm" | "md" }) {
  const s = KIND_STYLE[kind];
  return (
    <span
      className={`flex shrink-0 items-center justify-center rounded-md font-semibold ${
        size === "sm" ? "h-6 w-9 text-[8px]" : "h-8 w-10 text-[9px]"
      }`}
      style={{ backgroundColor: s.bg, color: s.fg }}
    >
      {kind}
    </span>
  );
}

function ProgressBar({ duration, delay = 0, color = C.purple }: { duration: number; delay?: number; color?: string }) {
  return (
    <div className="h-1.5 overflow-hidden rounded-full bg-[#E9E9EC]">
      <motion.div
        className="h-full origin-left rounded-full"
        style={{ backgroundColor: color }}
        initial={{ scaleX: 0 }}
        animate={{ scaleX: 1 }}
        transition={{ duration, delay, ease: [0.4, 0, 0.2, 1] }}
      />
    </div>
  );
}

/** Text that swaps from `before` to `after` once `at` seconds have passed. */
function StatusSwap({ before, after, at }: { before: string; after: string; at: number }) {
  const [done, setDone] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setDone(true), at * 1000);
    return () => clearTimeout(t);
  }, [at]);
  return (
    <AnimatePresence mode="wait" initial={false}>
      <motion.span
        key={done ? "after" : "before"}
        initial={{ opacity: 0, y: 4 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -4 }}
        transition={{ duration: 0.2 }}
        className={`inline-flex items-center gap-1 ${done ? "text-[#111114]" : "text-[#8A8A93]"}`}
      >
        {done && <Check className="h-3 w-3 text-[#4A12D0]" aria-hidden="true" />}
        {done ? after : before}
      </motion.span>
    </AnimatePresence>
  );
}

const pop = {
  initial: { opacity: 0, scale: 0.6 },
  animate: { opacity: 1, scale: 1 },
};

/* ── Left card, step 0: upload one PDF ──────────────────────────── */

function UploadDemo() {
  return (
    <div className="flex h-full flex-col gap-3">
      <div className="rounded-xl bg-white p-3">
        <div className="flex items-center gap-3">
          <KindBadge kind="PDF" />
          <div className="min-w-0 flex-1">
            <div className="flex items-center justify-between gap-2 text-[12px]">
              <span className="truncate font-medium">Q3_Board_Pack.pdf</span>
              <span className="shrink-0 text-[10px]">
                <StatusSwap before="Uploading…" after="Organized" at={1.6} />
              </span>
            </div>
            <div className="mt-2">
              <ProgressBar duration={1.1} />
            </div>
          </div>
        </div>
      </div>

      <motion.div
        className="rounded-xl bg-white p-3"
        initial={{ opacity: 0, y: 14 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 1.7, duration: 0.5, ease }}
      >
        <span className="text-[10px] text-[#8A8A93]">Summary</span>
        <p className="mt-1 text-[12px] leading-relaxed">
          Q3 board meeting pack. Revenue up 12%, two senior hires approved, and the office lease
          flagged for renewal.
        </p>
      </motion.div>

      <div className="flex flex-wrap gap-1.5">
        <motion.span
          {...pop}
          transition={{ type: "spring", stiffness: 380, damping: 18, delay: 2.3 }}
          className="rounded-full px-3 py-1 text-[12px] text-white"
          style={{ backgroundColor: C.purple }}
        >
          Finance
        </motion.span>
        {["#board", "#Q3", "#revenue", "#lease"].map((tag, i) => (
          <motion.span
            key={tag}
            {...pop}
            transition={{ type: "spring", stiffness: 380, damping: 18, delay: 2.5 + i * 0.12 }}
            className="rounded-full border-[1.5px] border-[#111114] bg-white px-3 py-0.5 text-[12px]"
          >
            {tag}
          </motion.span>
        ))}
      </div>
    </div>
  );
}

/* ── Left card, step 1: mixed formats, then a question ──────────── */

const MIXED: { kind: FileKind; name: string; before: string; after: string; dur: number }[] = [
  { kind: "MP3", name: "Team_Standup.mp3", before: "Transcribing…", after: "Transcript ready", dur: 1.4 },
  { kind: "MP4", name: "Product_Demo.mp4", before: "Transcribing…", after: "Transcript ready", dur: 1.8 },
  { kind: "XLSX", name: "Pricing_2026.xlsx", before: "Reading sheets…", after: "3 sheets indexed", dur: 1 },
];

function Waveform() {
  return (
    <span className="flex h-3 items-end gap-[2px]" aria-hidden="true">
      {[0.5, 1, 0.7, 0.9, 0.4].map((h, i) => (
        <motion.span
          key={i}
          className="h-full w-[2px] origin-bottom rounded-full"
          style={{ backgroundColor: C.pink }}
          animate={{ scaleY: [h, 0.3, h] }}
          transition={{ duration: 0.7, repeat: Infinity, delay: i * 0.1 }}
        />
      ))}
    </span>
  );
}

function FormatsDemo() {
  return (
    <div className="flex h-full flex-col gap-2">
      {MIXED.map((f, i) => (
        <motion.div
          key={f.name}
          className="flex items-center gap-3 rounded-xl bg-white p-2.5"
          initial={{ opacity: 0, x: -24 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ delay: i * 0.12, duration: 0.45, ease }}
        >
          <KindBadge kind={f.kind} size="sm" />
          <div className="min-w-0 flex-1">
            <div className="flex items-center justify-between gap-2 text-[11px]">
              <span className="flex min-w-0 items-center gap-1.5">
                <span className="truncate font-medium">{f.name}</span>
                {f.kind !== "XLSX" && <Waveform />}
              </span>
              <span className="shrink-0 text-[10px]">
                <StatusSwap before={f.before} after={f.after} at={0.3 + f.dur + i * 0.12} />
              </span>
            </div>
            <div className="mt-1.5">
              <ProgressBar duration={f.dur} delay={0.3 + i * 0.12} color={KIND_STYLE[f.kind].bg} />
            </div>
          </div>
        </motion.div>
      ))}

      <motion.p
        className="ml-auto mt-1 max-w-[90%] rounded-2xl px-3 py-2 text-[11px] text-white"
        style={{ backgroundColor: C.purple }}
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 2.5, duration: 0.4, ease }}
      >
        What did the team agree on in standup?
      </motion.p>
      <motion.p
        className="max-w-[92%] rounded-2xl bg-white px-3 py-2 text-[11px] leading-relaxed"
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 3.2, duration: 0.4, ease }}
      >
        Ship the export feature on Friday. Amna owns QA, and pricing stays as in Pricing_2026.
      </motion.p>
    </div>
  );
}

/* ── Left card, step 2: search, then build a chart ──────────────── */

const SPEND = [
  { label: "Northwind", value: 42, color: C.purple },
  { label: "Halden", value: 68, color: C.pink },
  { label: "Corvel", value: 31, color: C.yellow },
  { label: "Atlas", value: 55, color: C.orange },
];

function ChartDemo() {
  return (
    <div className="flex h-full flex-col gap-2.5">
      <motion.p
        className="ml-auto max-w-[92%] rounded-2xl px-3 py-2 text-[11px] text-white"
        style={{ backgroundColor: C.purple }}
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4, ease }}
      >
        Chart our Q3 spend by supplier from the invoices.
      </motion.p>

      <motion.div
        className="flex items-center gap-2 text-[10px]"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.5 }}
      >
        <motion.span
          animate={{ rotate: [0, 15, -15, 0] }}
          transition={{ duration: 0.8, repeat: 2 }}
          className="flex h-5 w-5 items-center justify-center rounded-full bg-white"
        >
          <Search className="h-3 w-3 text-[#4A12D0]" aria-hidden="true" />
        </motion.span>
        <StatusSwap before="Searching 214 files…" after="Read 4 invoices" at={1.5} />
      </motion.div>

      <motion.div
        className="flex flex-1 items-end gap-3 rounded-xl bg-white px-4 pb-3 pt-4"
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 1.7, duration: 0.4, ease }}
      >
        {SPEND.map((s, i) => (
          <div key={s.label} className="flex h-full flex-1 flex-col items-center justify-end gap-1.5">
            <motion.span
              className="text-[10px] font-medium tabular-nums"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 2.6 + i * 0.1 }}
            >
              ${s.value}k
            </motion.span>
            <motion.div
              className="w-full origin-bottom rounded-t-md"
              style={{ height: `${s.value}%`, backgroundColor: s.color }}
              initial={{ scaleY: 0 }}
              animate={{ scaleY: 1 }}
              transition={{ delay: 2 + i * 0.12, duration: 0.7, ease }}
            />
            <span className="text-[9px] text-[#8A8A93]">{s.label}</span>
          </div>
        ))}
      </motion.div>
    </div>
  );
}

const LEFT_VIEWS = [
  { title: "Upload & Organize", Demo: UploadDemo },
  { title: "Any Format", Demo: FormatsDemo },
  { title: "Ask & Chart", Demo: ChartDemo },
];

/* ── Right card: the workspace ──────────────────────────────────── */

interface Row {
  name: string;
  kind: FileKind;
  folder: string;
  isNew?: boolean;
  match?: boolean;
}

const WORKSPACE: { folder: string; files: number; tags: number; rows: Row[] }[] = [
  {
    folder: "Board",
    files: 215,
    tags: 89,
    rows: [
      { name: "Q3_Board_Pack.pdf", kind: "PDF", folder: "Board", isNew: true },
      { name: "Lease_Renewal_Draft.docx", kind: "DOCX", folder: "Legal" },
      { name: "Team_Offsite.mp4", kind: "MP4", folder: "Meetings" },
      { name: "Vendor_List.csv", kind: "CSV", folder: "Finance" },
    ],
  },
  {
    folder: "Meetings",
    files: 218,
    tags: 94,
    rows: [
      { name: "Team_Standup.mp3", kind: "MP3", folder: "Meetings", isNew: true },
      { name: "Product_Demo.mp4", kind: "MP4", folder: "Meetings", isNew: true },
      { name: "Pricing_2026.xlsx", kind: "XLSX", folder: "Finance", isNew: true },
      { name: "Q3_Board_Pack.pdf", kind: "PDF", folder: "Board" },
    ],
  },
  {
    folder: "Finance",
    files: 218,
    tags: 94,
    rows: [
      { name: "Halden_Invoice_0918.pdf", kind: "PDF", folder: "Finance", match: true },
      { name: "Atlas_Invoice_0930.pdf", kind: "PDF", folder: "Finance", match: true },
      { name: "Northwind_Invoice_0912.pdf", kind: "PDF", folder: "Finance", match: true },
      { name: "Corvel_Invoice_0921.pdf", kind: "PDF", folder: "Finance", match: true },
    ],
  },
];

const FOLDERS = ["Board", "Finance", "Legal", "Meetings", "HR"];

function CountTo({ value }: { value: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  const prev = useRef(value - 12);
  useEffect(() => {
    const from = prev.current;
    prev.current = value;
    const controls = animate(from, value, {
      duration: 1.2,
      ease: "easeOut",
      onUpdate: (v) => {
        if (ref.current) ref.current.textContent = String(Math.round(v));
      },
    });
    return () => controls.stop();
  }, [value]);
  return (
    <span ref={ref} className="tabular-nums">
      {value}
    </span>
  );
}

function WorkspaceCard({ step }: { step: number }) {
  const ws = WORKSPACE[step];
  return (
    <div className="rounded-3xl bg-[#F6F6F7] p-5">
      <h3 className="text-[19px]">Your Workspace</h3>
      <div className="mt-4 grid gap-4 sm:grid-cols-[140px_1fr]">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-1">
          <div className="flex h-[112px] flex-col justify-between rounded-xl p-3" style={{ backgroundColor: C.yellow }}>
            <span className="text-[10px] text-[#111114]/70">Files Organized</span>
            <span className="text-[34px] font-light leading-none text-[#111114]">
              <CountTo value={ws.files} />
            </span>
          </div>
          <div className="flex h-[112px] flex-col justify-between rounded-xl p-3" style={{ backgroundColor: C.pink }}>
            <span className="text-[10px] text-white/80">Auto Tags</span>
            <span className="text-[34px] font-light leading-none text-white">
              <CountTo value={ws.tags} />
            </span>
          </div>
        </div>

        <div className="flex min-w-0 flex-col">
          {/* Folder switcher, styled like the reference's range pills */}
          <div className="flex w-fit max-w-full overflow-x-auto rounded-full border border-[#D4D4D8] p-0.5 text-[10px]">
            {FOLDERS.map((f) => (
              <span key={f} className="relative whitespace-nowrap rounded-full px-2.5 py-1">
                {f === ws.folder && (
                  <motion.span
                    layoutId="active-folder"
                    className="absolute inset-0 rounded-full bg-[#111114]"
                    transition={{ type: "spring", stiffness: 400, damping: 32 }}
                  />
                )}
                <span className={`relative flex items-center gap-1 ${f === ws.folder ? "text-white" : "text-[#5B5B63]"}`}>
                  <Folder className="h-2.5 w-2.5" aria-hidden="true" />
                  {f}
                </span>
              </span>
            ))}
          </div>

          <ul className="mt-3 flex flex-col gap-1.5">
            <AnimatePresence initial={false} mode="popLayout">
              {ws.rows.map((r, i) => (
                <motion.li
                  key={r.name}
                  layout
                  initial={{ opacity: 0, x: 30 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: -30 }}
                  transition={{ duration: 0.45, delay: r.isNew || r.match ? 0.6 + i * 0.25 : 0, ease }}
                  className={`flex items-center gap-2.5 rounded-xl px-2.5 py-2 ${
                    r.match ? "bg-white ring-1 ring-[#4A12D0]/30" : "bg-white"
                  }`}
                >
                  <KindBadge kind={r.kind} size="sm" />
                  <span className="min-w-0 flex-1 truncate text-[11px] font-medium">{r.name}</span>
                  {r.isNew && (
                    <span className="shrink-0 rounded-full px-2 py-0.5 text-[9px] text-white" style={{ backgroundColor: C.purple }}>
                      New
                    </span>
                  )}
                  {r.match && (
                    <span className="shrink-0 rounded-full bg-[#111114] px-2 py-0.5 text-[9px] text-white">
                      Used in answer
                    </span>
                  )}
                  {!r.isNew && !r.match && (
                    <span className="shrink-0 text-[9px] text-[#8A8A93]">{r.folder}</span>
                  )}
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
        </div>
      </div>
    </div>
  );
}

/* ── Section ───────────────────────────────────────────────────── */

export function Overview() {
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { amount: 0.35 });
  const [step, setStep] = useState(0);

  useEffect(() => {
    if (!inView) return;
    const t = setTimeout(() => setStep((s) => (s + 1) % LEFT_VIEWS.length), STEP_MS);
    return () => clearTimeout(t);
  }, [inView, step]);

  const view = LEFT_VIEWS[step];

  return (
    <section id="overview" className="scroll-mt-24 bg-white px-5 pb-28 pt-28 sm:px-8">
      <motion.h2
        initial={{ opacity: 0, y: 40 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, amount: 0.6 }}
        transition={{ duration: 0.8, ease }}
        className="text-center text-[clamp(2.2rem,4.4vw,3.6rem)] font-normal leading-[1.08] tracking-[-0.025em]"
      >
        Ask Anything.
        <br />
        Get It Your Way.
      </motion.h2>

      <motion.div
        ref={ref}
        initial={{ opacity: 0, y: 60 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, amount: 0.25 }}
        transition={{ duration: 0.9, ease }}
        className="mx-auto mt-14 grid max-w-[1080px] gap-4 md:grid-cols-[0.95fr_1.15fr]"
      >
        {/* Left: what Archiva does, step by step */}
        <div className="flex flex-col rounded-3xl bg-[#F6F6F7] p-5">
          <AnimatePresence mode="wait">
            <motion.h3
              key={view.title}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -10 }}
              transition={{ duration: 0.35 }}
              className="text-[19px]"
            >
              {view.title}
            </motion.h3>
          </AnimatePresence>
          <div className="mt-4 h-[290px] overflow-hidden">
            <AnimatePresence mode="wait">
              <motion.div
                key={`${view.title}-${inView}`}
                className="h-full"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0, y: -12 }}
                transition={{ duration: 0.3 }}
              >
                {inView && <view.Demo />}
              </motion.div>
            </AnimatePresence>
          </div>
          <div className="mt-5 grid grid-cols-3 gap-2" aria-hidden="true">
            {SEGMENT_COLORS.map((color, i) => (
              <div key={color} className="h-1 overflow-hidden rounded-full" style={{ backgroundColor: `${color}33` }}>
                <motion.div
                  key={`${i}-${step}`}
                  className="h-full origin-left rounded-full"
                  style={{ backgroundColor: color }}
                  initial={{ scaleX: i < step ? 1 : 0 }}
                  animate={{ scaleX: i < step ? 1 : i === step && inView ? 1 : 0 }}
                  transition={{ duration: i === step ? STEP_MS / 1000 : 0, ease: "linear" }}
                />
              </div>
            ))}
          </div>
        </div>

        {/* Right: the workspace it keeps organized */}
        <WorkspaceCard step={step} />
      </motion.div>
      <p className="mt-4 text-center text-xs text-[#A1A1AA]">Example workspace</p>
    </section>
  );
}
