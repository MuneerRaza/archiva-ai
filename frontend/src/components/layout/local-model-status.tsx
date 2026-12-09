"use client";

import { Cpu } from "lucide-react";

import { useLocalBridgeStore } from "@/hooks/use-local-bridge";
import { cn } from "@/lib/utils";

/** Sidebar line showing whether this tab is serving the user's local model. */
export function LocalModelStatus({ collapsed }: { collapsed: boolean }) {
  const status = useLocalBridgeStore((s) => s.status);
  const reachable = useLocalBridgeStore((s) => s.modelReachable);
  const active = useLocalBridgeStore((s) => s.active);
  if (status === "off") return null;

  const [tone, text, hint] =
    status !== "connected"
      ? ["bg-amber-400", "Local model: reconnecting", "Reconnecting to Archiva. Keep this tab open."]
      : reachable === false
        ? ["bg-red-400", "Local model not running", "Start your local model (Ollama, LM Studio…). Chats and processing that use it will fail until it's running."]
        : active > 0
          ? ["bg-green-400 animate-pulse", "Local model working", "Your local model is answering. Keep this tab open."]
          : ["bg-green-400", "Local model ready", "This tab connects Archiva to your local model. Keep it open while you use it."];

  return (
    <div
      title={hint}
      className={cn(
        "mb-1 flex items-center rounded-lg text-[12px] text-muted-foreground",
        collapsed ? "justify-center px-2 py-2" : "gap-2.5 px-3 py-1.5",
      )}
    >
      <span className="relative flex h-4 w-4 shrink-0 items-center justify-center">
        <Cpu className="h-4 w-4" strokeWidth={1.75} />
        <span className={cn("absolute -right-0.5 -top-0.5 h-1.5 w-1.5 rounded-full", tone)} />
      </span>
      {!collapsed && <span className="truncate">{text}</span>}
    </div>
  );
}
