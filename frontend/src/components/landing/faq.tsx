"use client";

import { useId, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { ChevronDown } from "lucide-react";

const FAQS = [
  {
    q: "What kinds of files can I upload?",
    a: "PDFs, Word documents, spreadsheets, CSVs, plain text, source code, audio, and video. Upload single files or whole folders at once.",
  },
  {
    q: "How does Archiva organize my files?",
    a: "Each file is summarized, categorized, and tagged as soon as it's uploaded, so it's searchable and ready for questions right away.",
  },
  {
    q: "Which AI models does Archiva work with?",
    a: "Local models through Ollama or vLLM, or hosted models from OpenAI, Anthropic, Gemini, and Groq. Each workspace can use a different model.",
  },
  {
    q: "Can I keep my documents private?",
    a: "Yes. You can host Archiva yourself and run a local model, so your documents never leave your own infrastructure.",
  },
  {
    q: "Where can I see the code?",
    a: "The full source is on GitHub, including the backend, the web app, and setup instructions.",
  },
];

export function Faq() {
  const [open, setOpen] = useState<number | null>(null);
  const baseId = useId();

  return (
    <section id="faq" className="scroll-mt-24 bg-white px-5 py-24 sm:px-8" aria-labelledby="faq-heading">
      <h2
        id="faq-heading"
        className="text-center text-[clamp(2.2rem,4.4vw,3.6rem)] font-normal leading-[1.08] tracking-[-0.025em]"
      >
        Frequently Asked
        <br />
        Questions
      </h2>
      <div className="mx-auto mt-14 max-w-[760px]">
        {FAQS.map((item, i) => {
          const isOpen = open === i;
          return (
            <div key={item.q} className="border-b border-[#EDEDEF]">
              <button
                type="button"
                id={`${baseId}-q-${i}`}
                aria-expanded={isOpen}
                aria-controls={`${baseId}-a-${i}`}
                onClick={() => setOpen(isOpen ? null : i)}
                className="flex w-full items-center justify-between gap-6 py-5 text-left text-[15px] text-[#111114] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#4A12D0]"
              >
                {item.q}
                <motion.span animate={{ rotate: isOpen ? 180 : 0 }} transition={{ duration: 0.3 }}>
                  <ChevronDown className="h-4 w-4 text-[#5B5B63]" aria-hidden="true" />
                </motion.span>
              </button>
              <AnimatePresence initial={false}>
                {isOpen && (
                  <motion.div
                    id={`${baseId}-a-${i}`}
                    role="region"
                    aria-labelledby={`${baseId}-q-${i}`}
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: "auto", opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                    transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
                    className="overflow-hidden"
                  >
                    <p className="max-w-[60ch] pb-5 text-[14px] leading-relaxed text-[#5B5B63]">{item.a}</p>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          );
        })}
      </div>
    </section>
  );
}
