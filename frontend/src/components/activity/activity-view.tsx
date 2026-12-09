"use client";

/**
 * Activity: what processing is doing, one row per file (its latest run).
 *
 * Needs attention (failed, with a plain reason and Retry) first, then what's
 * running and queued, then finished files, newest first. Polls while anything
 * is active, and slowly otherwise so new uploads always appear.
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AlertCircle, CheckCircle2, Clock, Loader2, RefreshCw, RotateCw, Search, SlidersHorizontal } from "lucide-react";

import { explainError } from "@/components/files/file-status-badge";
import { ReprocessDialog } from "@/components/files/reprocess-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { getFileIcon } from "@/lib/file-icons";
import { useProcessingHistory, useReprocess } from "@/lib/queries/processing";
import { cn } from "@/lib/utils";
import { useUploadStore } from "@/stores/upload-store";
import type { ProcessingJob } from "@/types/models";

type Filter = "all" | "failed" | "active" | "done";

const STEP_LABELS: Record<string, string> = {
  extraction: "Text",
  ocr: "OCR",
  transcription: "Transcript",
  description: "Image",
  structure: "Headings",
  summary: "Summary",
  overview: "Organize",
};

function bucket(job: ProcessingJob): Exclude<Filter, "all"> {
  if (job.status === "failed") return "failed";
  if (job.status === "queued" || job.status === "running") return "active";
  return "done";
}

export function ActivityView({ workspaceId }: { workspaceId: string }) {
  const { data: jobs = [], isLoading, refetch, isFetching } = useProcessingHistory(workspaceId);
  const highlight = useSearchParams().get("file");
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [reprocess, setReprocess] = useState<ProcessingJob | null>(null);

  const uploadTotal = useUploadStore((s) => s.total);
  const uploadDone = useUploadStore((s) => s.done);
  const uploadPhase = useUploadStore((s) => s.folderPhase);
  const uploading = uploadPhase !== "idle" && uploadPhase !== "done";

  const counts = useMemo(() => {
    const c = { failed: 0, active: 0, done: 0 };
    for (const j of jobs) c[bucket(j)]++;
    return c;
  }, [jobs]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return jobs.filter(
      (j) =>
        (filter === "all" || bucket(j) === filter) &&
        (!q || `${j.folder_path ?? ""}/${j.file_name ?? ""}`.toLowerCase().includes(q)),
    );
  }, [jobs, filter, query]);

  const sections: { key: Exclude<Filter, "all">; title: string }[] = [
    { key: "failed", title: "Needs attention" },
    { key: "active", title: "In progress" },
    { key: "done", title: "Done" },
  ];

  useEffect(() => {
    if (!highlight || !jobs.length) return;
    document.getElementById(`job-${highlight}`)?.scrollIntoView({ block: "center" });
  }, [highlight, jobs.length]);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex h-12 shrink-0 items-center gap-3 border-b border-[var(--overlay-6)] px-4">
        <h1 className="text-[14px] font-semibold">Activity</h1>
        <span className="text-[12px] text-muted-foreground">{jobs.length} files</span>
        <Button variant="ghost" size="sm" className="ml-auto h-7" onClick={() => refetch()} aria-label="Refresh">
          <RefreshCw className={cn("h-3.5 w-3.5", isFetching && "animate-spin")} />
        </Button>
      </header>

      <div className="flex flex-wrap items-center gap-2 border-b border-[var(--overlay-6)] px-4 py-2.5">
        {(
          [
            ["all", "All", jobs.length],
            ["failed", "Needs attention", counts.failed],
            ["active", "In progress", counts.active],
            ["done", "Done", counts.done],
          ] as const
        ).map(([key, label, n]) => (
          <button
            key={key}
            onClick={() => setFilter(key)}
            className={cn(
              "flex h-7 items-center gap-1.5 rounded-md px-2.5 text-[12px] transition-colors",
              filter === key ? "bg-[var(--overlay-8)] text-foreground" : "text-muted-foreground hover:text-foreground",
              key === "failed" && n > 0 && "text-red-400",
            )}
          >
            {label}
            <span className="tabular-nums opacity-70">{n}</span>
          </button>
        ))}
        <div className="relative ml-auto w-full max-w-xs sm:w-64">
          <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search files or folders" className="h-8 pl-8 text-[13px]" />
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {uploading && (
          <div className="flex items-center gap-2 border-b border-[var(--overlay-6)] bg-primary/5 px-4 py-2 text-[12px]">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
            Uploading {uploadDone} of {uploadTotal} files. They appear here as they arrive.
          </div>
        )}

        {isLoading ? (
          <p className="p-6 text-[13px] text-muted-foreground">Loading…</p>
        ) : visible.length === 0 ? (
          <div className="flex flex-col items-center gap-2 p-12 text-center text-[13px] text-muted-foreground">
            <CheckCircle2 className="h-6 w-6" />
            {jobs.length === 0 ? "Nothing processed yet. Upload files and their progress shows here." : "Nothing matches."}
          </div>
        ) : (
          sections.map(({ key, title }) => {
            const rows = visible.filter((j) => bucket(j) === key);
            if (!rows.length) return null;
            return (
              <section key={key}>
                <h2 className="sticky top-0 z-10 flex items-center gap-2 border-b border-[var(--overlay-6)] bg-background/95 px-4 py-2 text-[12px] font-medium text-muted-foreground backdrop-blur">
                  {title}
                  <span className="tabular-nums">{rows.length}</span>
                </h2>
                <ul>
                  {rows.map((job) => (
                    <JobRow
                      key={job.id}
                      job={job}
                      workspaceId={workspaceId}
                      highlighted={job.file_id === highlight}
                      onReprocess={() => setReprocess(job)}
                    />
                  ))}
                </ul>
              </section>
            );
          })
        )}
      </div>

      {reprocess && (
        <ReprocessDialog
          workspaceId={workspaceId}
          fileId={reprocess.file_id}
          fileName={reprocess.file_name ?? ""}
          mimeType={reprocess.file_mime_type ?? ""}
          open
          onOpenChange={(open) => !open && setReprocess(null)}
        />
      )}
    </div>
  );
}

function JobRow({
  job,
  workspaceId,
  highlighted,
  onReprocess,
}: {
  job: ProcessingJob;
  workspaceId: string;
  highlighted: boolean;
  onReprocess: () => void;
}) {
  const retry = useReprocess(workspaceId);
  const kind = bucket(job);
  const icon = job.file_mime_type ? getFileIcon(job.file_mime_type) : null;
  const Icon = icon?.icon ?? Clock;
  const steps = Object.entries(job.steps ?? {}).filter(([, v]) => v !== "skipped");
  const failedStep = steps.find(([, v]) => v.startsWith("failed"));
  const raw = job.error_message || (failedStep ? failedStep[1].slice(7).trim() : "");

  return (
    <li
      id={`job-${job.file_id}`}
      className={cn(
        "group grid grid-cols-[20px_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 border-b border-[var(--overlay-4)] px-4 py-2.5",
        highlighted && "bg-primary/10",
      )}
    >
      <Icon className={cn("h-4 w-4", icon?.color ?? "text-muted-foreground")} />
      <div className="min-w-0">
        <Link
          href={`/app/${workspaceId}/file/${job.file_id}`}
          className="block truncate text-[13px] font-medium hover:underline"
          title={job.file_name ?? ""}
        >
          {job.file_name}
        </Link>
        <p className="truncate text-[12px] text-muted-foreground">
          {job.folder_path || "Home"}
          {kind === "done" && steps.length > 0 && (
            <> · {steps.map(([k, v]) => `${STEP_LABELS[k] ?? k}${v.startsWith("skipped:") ? " (skipped)" : ""}`).join(", ")}</>
          )}
        </p>
        {kind === "failed" && (
          <p className="mt-0.5 text-[12px] text-red-400" title={raw}>
            <AlertCircle className="mr-1 inline h-3 w-3 align-[-2px]" />
            {explainError(raw)}
          </p>
        )}
      </div>

      <div className="flex items-center gap-3 text-[12px] text-muted-foreground">
        {kind === "active" &&
          (job.status === "running" ? (
            <span className="flex items-center gap-2">
              <span className="h-1 w-16 overflow-hidden rounded bg-[var(--overlay-8)]">
                <span className="block h-full bg-primary transition-all" style={{ width: `${Math.max(5, job.progress)}%` }} />
              </span>
              <span className="tabular-nums">{Math.round(job.progress)}%</span>
            </span>
          ) : (
            <span>Queued</span>
          ))}
        {kind !== "active" && <span className="whitespace-nowrap">{timeAgo(job.completed_at ?? job.created_at)}</span>}
        {kind === "done" && duration(job) && <span className="hidden whitespace-nowrap sm:inline">took {duration(job)}</span>}
        {kind === "failed" ? (
          <Button size="sm" variant="outline" className="h-7" disabled={retry.isPending} onClick={() => retry.mutate({ fileId: job.file_id })}>
            <RotateCw className="mr-1 h-3.5 w-3.5" />
            Retry
          </Button>
        ) : kind === "done" ? (
          <Button
            size="sm"
            variant="ghost"
            className="h-7 opacity-0 transition-opacity focus-visible:opacity-100 group-hover:opacity-100"
            onClick={onReprocess}
            title="Run processing steps again"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
          </Button>
        ) : null}
      </div>
    </li>
  );
}

function duration(job: ProcessingJob): string | null {
  if (!job.started_at || !job.completed_at) return null;
  const s = Math.max(0, (new Date(job.completed_at).getTime() - new Date(job.started_at).getTime()) / 1000);
  return s < 60 ? `${Math.round(s)}s` : `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
}

function timeAgo(dateStr: string): string {
  const s = Math.floor((Date.now() - new Date(dateStr).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)}d ago`;
  return new Date(dateStr).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
