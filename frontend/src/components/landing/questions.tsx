"use client";

import { motion } from "motion/react";

/* Example questions in the reference's testimonial-card style. Not testimonials. */
const QUESTIONS = [
  {
    team: "Procurement",
    q: "Go through every vendor contract we signed this year and list the renewal date, the notice period, and whether it renews automatically. Put it in a table I can share with finance.",
  },
  {
    team: "Leadership",
    q: "Summarize the last four board packs on one page. Which decisions were made, and what is still open?",
  },
  {
    team: "HR",
    q: "Which of our policies mention remote work, and do any of them contradict each other?",
  },
  {
    team: "Finance",
    q: "Find every invoice over $5,000 from the third quarter and group them by supplier.",
  },
  {
    team: "Legal",
    q: "Compare the two office lease drafts and tell me exactly what changed in the termination clause.",
  },
  {
    team: "Operations",
    q: "Pull the action items out of last month's meeting notes and turn them into a checklist with owners and due dates.",
  },
];

export function Questions() {
  return (
    <section className="bg-white px-5 py-24 sm:px-8" aria-labelledby="questions-heading">
      <h2
        id="questions-heading"
        className="text-center text-[clamp(2.2rem,4.4vw,3.6rem)] font-normal leading-[1.08] tracking-[-0.025em]"
      >
        What Would You Ask?
      </h2>
      <div className="mx-auto mt-14 max-w-[1000px] columns-1 gap-4 sm:columns-2 lg:columns-3">
        {QUESTIONS.map((item, i) => (
          <motion.figure
            key={item.team}
            initial={{ opacity: 0, y: 50 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.3 }}
            transition={{ duration: 0.7, delay: (i % 3) * 0.1, ease: [0.16, 1, 0.3, 1] }}
            className="mb-4 break-inside-avoid rounded-2xl bg-[#F6F6F7] p-6"
          >
            <span aria-hidden="true" className="block text-[44px] font-semibold leading-[0.6] text-[#4A12D0]">
              &ldquo;
            </span>
            <blockquote className="mt-4 text-[14px] leading-relaxed text-[#111114]">{item.q}</blockquote>
            <figcaption className="mt-8 text-[13px]">
              <span className="block font-medium text-[#111114]">{item.team} team</span>
              <span className="text-[#A1A1AA]">Example question</span>
            </figcaption>
          </motion.figure>
        ))}
      </div>
    </section>
  );
}
