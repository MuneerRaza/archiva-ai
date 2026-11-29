"use client";

import {
  Eye,
  FileText,
  FolderOpen,
  Search,
  Sparkles,
  Table2,
  Wrench,
} from "lucide-react";

import { cn } from "@/lib/utils";
import type { ToolCallEvent } from "@/stores/chat-store";

const TOOL_ICONS: Record<string, typeof Search> = {
  ls: FolderOpen,
  outline: Eye,
  grep: Search,
  read: FileText,
  query_table: Table2,
  research: Sparkles,
};

const TOOL_LABELS: Record<string, string> = {
  ls: "Browse",
  outline: "Look at",
  grep: "Search",
  read: "Read",
  query_table: "Query table",
  research: "Research",
};

const str = (v: unknown) => (typeof v === "string" ? v : "");
const quote = (v: string) => `\u201c${v}\u201d`;

/** One short line describing what the tool is doing, e.g. `“invoice” in /Finance`. */
function describe(name: string, args: Record<string, unknown>): string {
  const path = str(args.path);
  switch (name) {
    case "ls": {
      const pattern = str(args.pattern);
      const where = path && path !== "/" ? path : "all files";
      return pattern ? `${pattern} in ${where}` : where;
    }
    case "grep": {
      const where = path && path !== "/" ? ` in ${path}` : "";
      return `${quote(str(args.pattern))}${where}`;
    }
    case "read": {
      if (typeof args.page === "number") return `${path} · page ${args.page}`;
      const start = typeof args.start_line === "number" ? args.start_line : 1;
      return start > 1 ? `${path} · from line ${start}` : path;
    }
    case "query_table":
      return path;
    case "research":
      return str(args.task).slice(0, 90);
    default:
      return path;
  }
}

interface ToolCallCardProps {
  toolCall: ToolCallEvent;
}

export function ToolCallCard({ toolCall }: ToolCallCardProps) {
  const Icon = TOOL_ICONS[toolCall.name] ?? Wrench;
  const label = TOOL_LABELS[toolCall.name] ?? toolCall.name;
  const isRunning = toolCall.status === "running";

  const argsDisplay = describe(toolCall.name, toolCall.arguments);

  return (
    <div className={cn(
      "my-1 rounded-lg border bg-[var(--overlay-2)] transition-colors",
      isRunning
        ? "border-primary/30 bg-primary/[0.03]"
        : "border-[var(--overlay-8)]",
    )}>
      <div className="flex items-center gap-2 px-3 py-2 text-xs rounded-lg">
        {isRunning ? (
          <div className="relative h-4 w-4 shrink-0">
            <div className="absolute inset-0 animate-ping rounded-full bg-primary/30" />
            <div className="absolute inset-0.5 rounded-full bg-primary/60" />
          </div>
        ) : (
          <Icon className="h-3.5 w-3.5 shrink-0 text-primary" />
        )}
        {isRunning && <Icon className="h-3.5 w-3.5 shrink-0 text-primary" />}
        <span className="font-medium text-foreground">{label}</span>
        {argsDisplay && (
          <span className="truncate text-muted-foreground">
            {argsDisplay}
          </span>
        )}
        {isRunning && (
          <span className="ml-auto text-[10px] text-primary/70">working…</span>
        )}
      </div>
    </div>
  );
}

// Variant for displaying tool calls from message history (not live streaming)
interface ToolCallMessageProps {
  toolName: string;
  toolArgs: Record<string, unknown> | null;
  toolResult?: Record<string, unknown> | null;
}

export function ToolCallMessage({ toolName, toolArgs, toolResult }: ToolCallMessageProps) {
  const tc: ToolCallEvent = {
    id: `hist-${toolName}`,
    name: toolName,
    arguments: toolArgs ?? {},
    result: toolResult ?? undefined,
    status: "done",
  };
  return <ToolCallCard toolCall={tc} />;
}
