"use client";

import { useState } from "react";
import Link from "next/link";
import { Loader2, RotateCw } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { useProcessingStatus, useReprocess } from "@/lib/queries/processing";
import { cn } from "@/lib/utils";
import type { FileStatus } from "@/types/models";

const STATUS_CONFIG: Record<
  FileStatus,
  { label: string; className: string; spinning?: boolean }
> = {
  uploaded: {
    label: "Uploaded",
    className: "bg-zinc-500/10 text-zinc-400 border-zinc-500/20",
  },
  processing: {
    label: "Processing",
    className: "bg-yellow-500/10 text-yellow-400 border-yellow-500/20",
    spinning: true,
  },
  ready: {
    label: "Processed",
    className: "bg-green-500/10 text-green-400 border-green-500/20",
  },
  partial: {
    label: "Partial",
    className: "bg-orange-500/10 text-orange-400 border-orange-500/20",
  },
  failed: {
    label: "Failed",
    className: "bg-red-500/10 text-red-400 border-red-500/20",
  },
};

interface FileStatusBadgeProps {
  status: FileStatus;
  compact?: boolean;
  /** With both set, a failed badge opens the reason, Retry and a link to Activity. */
  workspaceId?: string;
  fileId?: string;
}

/** Plain-language reason for common processing errors. */
export function explainError(raw: string | null | undefined): string {
  const msg = raw ?? "";
  if (/0x00|nul|invalid byte sequence/i.test(msg)) return "The file's text had an invalid hidden character. This is fixed now, so Retry should work.";
  if (/rate.?limit|429|quota/i.test(msg)) return "The AI provider's free-tier limit was reached. Retry in a little while.";
  if (/authentication|401|api key/i.test(msg)) return "The AI model's API key was rejected. Check it in Settings → AI Models.";
  if (/connect|unreachable|timed out|timeout/i.test(msg)) return "Couldn't reach the AI model. Check that it's running, then retry.";
  if (/password|encrypted/i.test(msg)) return "The file is password-protected, so its text can't be read.";
  if (msg) return "Something went wrong while reading this file.";
  return "No reason was recorded.";
}

function FailureDetails({ workspaceId, fileId }: { workspaceId: string; fileId: string }) {
  const [open, setOpen] = useState(false);
  const { data: job, isLoading } = useProcessingStatus(workspaceId, fileId, { enabled: open });
  const reprocess = useReprocess(workspaceId);
  const failedSteps = Object.entries(job?.steps ?? {}).filter(([, v]) => v.startsWith("failed"));
  const raw = job?.error_message || failedSteps.map(([k, v]) => `${k}: ${v.slice(7).trim()}`).join("; ");

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          onClick={(e) => e.stopPropagation()}
          onDoubleClick={(e) => e.stopPropagation()}
          className="rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-400/50"
        >
          <Badge variant="outline" className={cn("cursor-pointer gap-1 text-[11px] font-medium", STATUS_CONFIG.failed.className)}>
            Failed
          </Badge>
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 space-y-3" onClick={(e) => e.stopPropagation()}>
        <p className="text-[13px] font-medium">Why it failed</p>
        {isLoading ? (
          <p className="text-[13px] text-muted-foreground">Loading…</p>
        ) : (
          <>
            <p className="text-[13px]">{explainError(raw)}</p>
            {raw && <p className="break-words rounded bg-[var(--overlay-4)] p-2 font-mono text-[11px] text-muted-foreground">{raw}</p>}
          </>
        )}
        <div className="flex items-center justify-between gap-2">
          <Link href={`/app/${workspaceId}/activity?file=${fileId}`} className="text-[12px] text-primary hover:underline">
            Open in Activity
          </Link>
          <Button
            size="sm"
            disabled={reprocess.isPending}
            onClick={() => reprocess.mutate({ fileId }, { onSuccess: () => setOpen(false) })}
          >
            <RotateCw className="mr-1.5 h-3.5 w-3.5" />
            Retry
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  );
}

export function FileStatusBadge({ status, compact, workspaceId, fileId }: FileStatusBadgeProps) {
  if (status === "failed" && !compact && workspaceId && fileId) {
    return <FailureDetails workspaceId={workspaceId} fileId={fileId} />;
  }
  const config = STATUS_CONFIG[status];

  if (compact) {
    // Only show dot while actively processing
    if (status !== "processing") return null;
    return (
      <span className="relative inline-flex h-2 w-2">
        <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-yellow-400 opacity-75" />
        <span className="relative inline-flex h-2 w-2 rounded-full bg-yellow-400" />
      </span>
    );
  }

  return (
    <Badge
      variant="outline"
      className={cn("gap-1 text-[11px] font-medium", config.className)}
    >
      {config.spinning && (
        <Loader2 className="h-3 w-3 animate-spin" />
      )}
      {config.label}
    </Badge>
  );
}
