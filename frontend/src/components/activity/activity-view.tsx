"use client";

/**
 * Activity: what processing is doing, one row per file (its latest run).
 *
 * Top to bottom: files still uploading, files being processed, the queue
 * (next in line first), failures (with a plain reason and Retry), then
 * finished files, newest first. Refreshes as each upload lands and every few
 * seconds while anything is active.
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AlertCircle, Check, CheckCircle2, ChevronDown, ChevronRight, Clock, Loader2, Minus, RefreshCw, RotateCw, Search, SlidersHorizontal, Upload, X } from "lucide-react";

import { explainError } from "@/components/files/file-status-badge";
import { ReprocessDialog } from "@/components/files/reprocess-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { getFileIcon } from "@/lib/file-icons";
import { useRetryUpload } from "@/hooks/use-uploader";
import { useProcessingHistory, useReprocess } from "@/lib/queries/processing";
import { cn } from "@/lib/utils";
import { type UploadItem, useUploadStore } from "@/stores/upload-store";
import type { ProcessingJob } from "@/types/models";

type Filter = "all" | "failed" | "active" | "done";
type GroupBy = "status" | "folder" | "date" | "type" | "none";
type TypeFilter = "all" | "pdf" | "word" | "sheet" | "text" | "image" | "audio" | "video" | "other";
type TimeFilter = "any" | "today" | "7d" | "30d";

const TYPE_LABELS: Record<TypeFilter, string> = {
  all: "All types", pdf: "PDF", word: "Word", sheet: "Spreadsheets", text: "Text & code",
  image: "Images", audio: "Audio", video: "Video", other: "Other",
};

function fileType(mimeType: string | null | undefined, fileName: string | null | undefined): Exclude<TypeFilter, "all"> {
  const mime = mimeType ?? "";
  const name = (fileName ?? "").toLowerCase();
  if (mime === "application/pdf") return "pdf";
  if (mime.includes("word") || /\.docx?$/.test(name)) return "word";
  if (mime.includes("sheet") || mime.includes("excel") || /\.(xlsx?|csv)$/.test(name)) return "sheet";
  if (mime.startsWith("image/")) return "image";
  if (mime.startsWith("audio/")) return "audio";
  if (mime.startsWith("video/")) return "video";
  if (mime.startsWith("text/") || /\.(md|json|py|js|ts|ya?ml)$/.test(name)) return "text";
  return "other";
}

function dayLabel(dateStr: string): string {
  const d = new Date(dateStr);
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((start(new Date()) - start(d)) / 86400000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return d.toLocaleDateString(undefined, { weekday: "long" });
  return d.toLocaleDateString(undefined, { month: "long", day: "numeric", year: "numeric" });
}

type Status = "running" | "queued" | "failed" | "done";
const STATUS_RANK: Record<Status, number> = { running: 0, queued: 1, failed: 2, done: 3 };
const STATUS_TITLES: Record<Status, string> = {
  running: "Processing",
  queued: "Queued",
  failed: "Needs attention",
  done: "Done",
};

function statusOf(job: ProcessingJob): Status {
  if (job.status === "running") return "running";
  if (job.status === "queued") return "queued";
  return job.status === "failed" ? "failed" : "done";
}

const time = (d: string | null | undefined) => (d ? new Date(d).getTime() : 0);

/** Processing first, then the queue in the order it runs, then the rest newest first. */
function compareJobs(a: ProcessingJob, b: ProcessingJob): number {
  const sa = statusOf(a);
  const sb = statusOf(b);
  if (sa !== sb) return STATUS_RANK[sa] - STATUS_RANK[sb];
  if (sa === "running") return time(a.started_at) - time(b.started_at);
  if (sa === "queued") return time(a.created_at) - time(b.created_at);
  return time(b.completed_at ?? b.created_at) - time(a.completed_at ?? a.created_at);
}

const MAX_UPLOAD_ROWS = 100;

const STEP_LABELS: Record<string, string> = {
  extraction: "Text",
  ocr: "OCR",
  transcription: "Transcript",
  description: "Image",
  structure: "Headings",
  summary: "Summary",
  overview: "Organize",
};

// Longer names for the step list under a file, in pipeline order.
const STEP_DETAILS: [string, string][] = [
  ["extraction", "Read text"],
  ["ocr", "Read scanned pages (OCR)"],
  ["transcription", "Transcribe audio"],
  ["description", "Describe image"],
  ["structure", "Find headings"],
  ["summary", "Write summary"],
  ["overview", "Organize (overview, category, tags, key facts)"],
];

function bucket(job: ProcessingJob): Exclude<Filter, "all"> {
  if (job.status === "failed") return "failed";
  if (job.status === "queued" || job.status === "running") return "active";
  return "done";
}

export function ActivityView({ workspaceId }: { workspaceId: string }) {
  const { data: jobs = [], isLoading, refetch, isFetching, dataUpdatedAt: now } = useProcessingHistory(workspaceId);
  const highlight = useSearchParams().get("file");
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [groupBy, setGroupBy] = useState<GroupBy>("status");
  const [typeFilter, setTypeFilter] = useState<TypeFilter>("all");
  const [timeFilter, setTimeFilter] = useState<TimeFilter>("any");
  const [reprocess, setReprocess] = useState<ProcessingJob | null>(null);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const toggleGroup = (key: string) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  const uploadItems = useUploadStore((s) => s.items);
  const uploadPhase = useUploadStore((s) => s.folderPhase);
  const uploadTotal = useUploadStore((s) => s.total);
  const uploadDone = useUploadStore((s) => s.done);
  const uploading = uploadPhase !== "idle" && uploadPhase !== "done";

  const counts = useMemo(() => {
    const c = { failed: 0, active: 0, done: 0 };
    for (const j of jobs) c[bucket(j)]++;
    for (const u of uploadItems) c[u.status === "failed" ? "failed" : "active"]++;
    return c;
  }, [jobs, uploadItems]);
  const allCount = jobs.length + uploadItems.length;

  const visibleUploads = useMemo(() => {
    const q = query.trim().toLowerCase();
    return uploadItems.filter(
      (u) =>
        (filter === "all" || (filter === "failed") === (u.status === "failed")) &&
        filter !== "done" &&
        (typeFilter === "all" || fileType(u.file.type, u.file.name) === typeFilter) &&
        (!q || `${u.dir}/${u.file.name}`.toLowerCase().includes(q)),
    );
  }, [uploadItems, filter, query, typeFilter]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    // `now` is when the data last refreshed (every few seconds), not render time.
    const since = { any: 0, today: new Date(now).setHours(0, 0, 0, 0), "7d": now - 7 * 86400000, "30d": now - 30 * 86400000 }[timeFilter];
    return jobs.filter(
      (j) =>
        (filter === "all" || bucket(j) === filter) &&
        (typeFilter === "all" || fileType(j.file_mime_type, j.file_name) === typeFilter) &&
        new Date(j.created_at).getTime() >= since &&
        (!q || `${j.folder_path ?? ""}/${j.file_name ?? ""}`.toLowerCase().includes(q)),
    ).sort(compareJobs);
  }, [jobs, filter, query, typeFilter, timeFilter, now]);

  // Groups in display order; rows inside keep the compareJobs order.
  const groups = useMemo(() => {
    if (groupBy === "none") return [{ key: "all", title: "", rows: visible }];
    const keyOf = (j: ProcessingJob): [string, string, string | number] => {
      switch (groupBy) {
        case "status": {
          const st = statusOf(j);
          return [st, STATUS_TITLES[st], STATUS_RANK[st]];
        }
        case "folder":
          return [j.folder_path ?? "/", j.folder_path || "Home", (j.folder_path ?? "").toLowerCase()];
        case "date": {
          const label = dayLabel(j.created_at);
          return [label, label, -new Date(new Date(j.created_at).toDateString()).getTime()];
        }
        case "type": {
          const t = fileType(j.file_mime_type, j.file_name);
          return [t, TYPE_LABELS[t], TYPE_LABELS[t]];
        }
      }
    };
    const map = new Map<string, { key: string; title: string; order: string | number; rows: ProcessingJob[] }>();
    for (const j of visible) {
      const [key, title, order] = keyOf(j);
      if (!map.has(key)) map.set(key, { key, title, order, rows: [] });
      map.get(key)!.rows.push(j);
    }
    return [...map.values()].sort((a, b) => (a.order < b.order ? -1 : a.order > b.order ? 1 : 0));
  }, [visible, groupBy]);

  useEffect(() => {
    if (!highlight || !jobs.length) return;
    document.getElementById(`job-${highlight}`)?.scrollIntoView({ block: "center" });
  }, [highlight, jobs.length]);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex h-12 shrink-0 items-center gap-3 border-b border-[var(--overlay-6)] px-4">
        <h1 className="text-[14px] font-semibold">Activity</h1>
        <span className="text-[12px] text-muted-foreground">{allCount} files</span>
        <Button variant="ghost" size="sm" className="ml-auto h-7" onClick={() => refetch()} aria-label="Refresh">
          <RefreshCw className={cn("h-3.5 w-3.5", isFetching && "animate-spin")} />
        </Button>
      </header>

      <div className="flex flex-wrap items-center gap-2 border-b border-[var(--overlay-6)] px-4 py-2.5">
        {(
          [
            ["all", "All", allCount],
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
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <Select value={typeFilter} onValueChange={(v) => setTypeFilter(v as TypeFilter)}>
            <SelectTrigger size="sm" className="h-8 w-[130px] text-[12px]" aria-label="File type">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {(Object.keys(TYPE_LABELS) as TypeFilter[]).map((t) => (
                <SelectItem key={t} value={t}>{TYPE_LABELS[t]}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={timeFilter} onValueChange={(v) => setTimeFilter(v as TimeFilter)}>
            <SelectTrigger size="sm" className="h-8 w-[120px] text-[12px]" aria-label="Time">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="any">Any time</SelectItem>
              <SelectItem value="today">Today</SelectItem>
              <SelectItem value="7d">Last 7 days</SelectItem>
              <SelectItem value="30d">Last 30 days</SelectItem>
            </SelectContent>
          </Select>
          <Select value={groupBy} onValueChange={(v) => setGroupBy(v as GroupBy)}>
            <SelectTrigger size="sm" className="h-8 w-[150px] text-[12px]" aria-label="Group by">
              <span className="text-muted-foreground">Group:</span>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="status">Status</SelectItem>
              <SelectItem value="folder">Folder</SelectItem>
              <SelectItem value="date">Date</SelectItem>
              <SelectItem value="type">File type</SelectItem>
              <SelectItem value="none">None</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="relative w-full sm:w-56">
          <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search files or folders" className="h-8 pl-8 text-[13px]" />
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {(uploading || visibleUploads.length > 0) && filter !== "done" && (
          <UploadSection
            items={visibleUploads}
            uploading={uploading}
            phase={uploadPhase}
            done={uploadDone}
            total={uploadTotal}
            workspaceId={workspaceId}
          />
        )}

        {isLoading ? (
          <p className="p-6 text-[13px] text-muted-foreground">Loading…</p>
        ) : visible.length === 0 ? (
          visibleUploads.length > 0 || uploading ? null : (
          <div className="flex flex-col items-center gap-2 p-12 text-center text-[13px] text-muted-foreground">
            <CheckCircle2 className="h-6 w-6" />
            {jobs.length === 0 ? "Nothing processed yet. Upload files and their progress shows here." : "Nothing matches."}
          </div>
          )
        ) : (
          groups.map(({ key, title, rows }) => {
            const isCollapsed = collapsed.has(`${groupBy}:${key}`);
            return (
              <section key={key}>
                {title && (
                  <h2 className="sticky top-0 z-10 border-b border-[var(--overlay-6)] bg-background/95 backdrop-blur">
                    <button
                      onClick={() => toggleGroup(`${groupBy}:${key}`)}
                      aria-expanded={!isCollapsed}
                      className="flex w-full items-center gap-2 px-4 py-2 text-left text-[12px] font-medium text-muted-foreground hover:text-foreground"
                    >
                      {isCollapsed ? <ChevronRight className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                      {title}
                      <span className="tabular-nums">{rows.length}</span>
                    </button>
                  </h2>
                )}
                {!isCollapsed && <ul>
                  {rows.map((job) => (
                    <JobRow
                      key={job.id}
                      job={job}
                      workspaceId={workspaceId}
                      highlighted={job.file_id === highlight}
                      onReprocess={() => setReprocess(job)}
                    />
                  ))}
                </ul>}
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

function UploadSection({
  items,
  uploading,
  phase,
  done,
  total,
  workspaceId,
}: {
  items: UploadItem[];
  uploading: boolean;
  phase: string;
  done: number;
  total: number;
  workspaceId: string;
}) {
  const cancel = useUploadStore((s) => s.cancelFolderUpload);
  const failed = items.filter((i) => i.status === "failed").length;
  const shown = items.slice(0, MAX_UPLOAD_ROWS);
  const title = uploading
    ? phase === "checking"
      ? "Checking for duplicates"
      : phase === "creating-folders"
        ? "Creating folders"
        : `Uploading ${done} of ${total}`
    : "Uploads that failed";

  return (
    <section>
      <h2 className="sticky top-0 z-10 flex items-center gap-2 border-b border-[var(--overlay-6)] bg-background/95 px-4 py-2 text-[12px] font-medium text-muted-foreground backdrop-blur">
        {uploading && <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />}
        {title}
        {failed > 0 && uploading && <span className="text-red-400">{failed} failed</span>}
        {uploading && (
          <Button variant="ghost" size="sm" className="ml-auto h-6 text-[12px]" onClick={cancel}>
            Stop upload
          </Button>
        )}
      </h2>
      <ul>
        {shown.map((item) => (
          <UploadRow key={item.key} item={item} workspaceId={workspaceId} />
        ))}
      </ul>
      {items.length > shown.length && (
        <p className="border-b border-[var(--overlay-4)] px-4 py-2 text-[12px] text-muted-foreground">
          and {items.length - shown.length} more waiting
        </p>
      )}
    </section>
  );
}

function UploadRow({ item, workspaceId }: { item: UploadItem; workspaceId: string }) {
  const retry = useRetryUpload(workspaceId);
  const remove = useUploadStore((s) => s.removeItem);
  const icon = item.file.type ? getFileIcon(item.file.type) : null;
  const Icon = icon?.icon ?? Upload;

  return (
    <li className="group grid grid-cols-[20px_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 border-b border-[var(--overlay-4)] px-4 py-2.5">
      <Icon className={cn("h-4 w-4", icon?.color ?? "text-muted-foreground")} />
      <div className="min-w-0">
        <p className="truncate text-[13px] font-medium" title={item.file.name}>{item.file.name}</p>
        <p className="truncate text-[12px] text-muted-foreground">
          {item.dir ? `${item.dir} · ` : ""}{formatSize(item.file.size)}
        </p>
        {item.status === "failed" && (
          <p className="mt-0.5 text-[12px] text-red-400" title={item.error}>
            <AlertCircle className="mr-1 inline h-3 w-3 align-[-2px]" />
            Upload failed{item.error ? `: ${item.error}` : ""}
          </p>
        )}
      </div>
      <div className="flex items-center gap-2 text-[12px] text-muted-foreground">
        {item.status === "uploading" && (
          <span className="flex items-center gap-1.5">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
            Uploading
          </span>
        )}
        {item.status === "waiting" && <span>Waiting</span>}
        {item.status === "failed" && (
          <>
            <Button size="sm" variant="outline" className="h-7" onClick={() => retry(item)}>
              <RotateCw className="mr-1 h-3.5 w-3.5" />
              Retry
            </Button>
            <Button size="sm" variant="ghost" className="h-7 w-7 p-0" onClick={() => remove(item.key)} aria-label="Dismiss">
              <X className="h-3.5 w-3.5" />
            </Button>
          </>
        )}
      </div>
    </li>
  );
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(0)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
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
  // Running files show their steps on their own; others open with the chevron.
  const [openChoice, setOpenChoice] = useState<boolean | null>(null);
  const open = openChoice ?? job.status === "running";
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
        <Button
          size="sm"
          variant="ghost"
          className="h-7 w-7 p-0"
          onClick={() => setOpenChoice(!open)}
          aria-expanded={open}
          aria-label={open ? "Hide steps" : "Show steps"}
          title={open ? "Hide steps" : "Show what was done"}
        >
          <ChevronDown className={cn("h-3.5 w-3.5 transition-transform", open && "rotate-180")} />
        </Button>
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
      {open && <StepList job={job} />}
    </li>
  );
}

function StepList({ job }: { job: ProcessingJob }) {
  const recorded = job.steps ?? {};
  const rows = STEP_DETAILS.filter(([key]) => key in recorded);
  const running = job.status === "running" || job.status === "queued";
  return (
    <ul className="col-span-2 col-start-2 mt-1 space-y-1 rounded-md bg-[var(--overlay-3)] px-3 py-2 text-[12px]">
      {rows.map(([key, label]) => {
        const value = recorded[key];
        const [state, ...rest] = value.split(":");
        const reason = rest.join(":").trim();
        return (
          <li key={key} className="flex items-start gap-2">
            {state === "completed" ? (
              <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-green-500" />
            ) : state === "failed" ? (
              <X className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-400" />
            ) : (
              <Minus className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
            )}
            <span className={cn(state === "skipped" && "text-muted-foreground")}>
              {label}
              {state === "skipped" && <> · skipped{reason ? `: ${reason}` : ""}</>}
              {state === "failed" && reason && <span className="text-red-400"> · {explainError(reason)}</span>}
            </span>
          </li>
        );
      })}
      {running && (
        <li className="flex items-center gap-2 text-muted-foreground">
          <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
          {job.status === "queued" ? "Waiting for its turn" : "Working on the next step…"}
        </li>
      )}
      {!running && rows.length === 0 && <li className="text-muted-foreground">No steps recorded.</li>}
    </ul>
  );
}

function duration(job: ProcessingJob): string | null {
  if (!job.started_at || !job.completed_at) return null;
  const s = Math.max(0, (new Date(job.completed_at).getTime() - new Date(job.started_at).getTime()) / 1000);
  if (s < 1) return "under 1s";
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
