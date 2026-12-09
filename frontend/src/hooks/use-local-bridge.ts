"use client";

/**
 * Lets the server use models running on this computer (Ollama, LM Studio,
 * llama-server). The server can't reach localhost on the user's machine, so
 * this tab keeps a WebSocket open to /api/bridge and makes the model calls
 * for it, streaming the answers back. See backend app/services/ai/bridge.py.
 *
 * Connects only while the user has a local model (or is setting one up), and
 * only ever calls the addresses of their own local models.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { create } from "zustand";

import { useAIModels } from "@/lib/queries/ai-models";
import { createClient } from "@/lib/supabase/client";

const API_BASE = process.env.NEXT_PUBLIC_API_URL?.trim() ?? "";
const PING_EVERY = 30_000;

export type BridgeStatus = "off" | "connecting" | "connected" | "offline";

interface BridgeState {
  status: BridgeStatus;
  /** Whether the local model answered the last check (null: not checked yet). */
  modelReachable: boolean | null;
  /** Requests the tab is relaying right now. */
  active: number;
  /** Extra address allowed while the Add Model dialog tests a new local model. */
  testingOrigin: string | null;
  setTestingOrigin: (origin: string | null) => void;
}

export const useLocalBridgeStore = create<BridgeState>((set) => ({
  status: "off",
  modelReachable: null,
  active: 0,
  testingOrigin: null,
  setTestingOrigin: (origin) => set({ testingOrigin: origin }),
}));

function socketUrl(): string {
  if (API_BASE) return `${API_BASE.replace(/^http/, "ws")}/api/bridge`;
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}/api/bridge`;
}

export function originOf(url: string): string | null {
  try {
    return new URL(url).origin;
  } catch {
    return null;
  }
}

function toBase64(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(binary);
}

function fromBase64(data: string): Uint8Array<ArrayBuffer> {
  const binary = atob(data);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

interface RelayRequest {
  type: "request";
  id: string;
  method: string;
  url: string;
  headers: Record<string, string>;
  body: string;
}

export function useLocalBridge() {
  const { data: models } = useAIModels();
  const testingOrigin = useLocalBridgeStore((s) => s.testingOrigin);

  const localOrigins = useMemo(() => {
    const origins = new Set<string>();
    for (const m of models ?? []) {
      if (m.provider !== "local") continue;
      const o = originOf(m.base_url || "http://localhost:11434");
      if (o) origins.add(o);
    }
    return origins;
  }, [models]);

  const allowed = useRef<Set<string>>(new Set());
  useEffect(() => {
    allowed.current = new Set([...localOrigins, ...(testingOrigin ? [testingOrigin] : [])]);
  }, [localOrigins, testingOrigin]);

  // Stay connected a few seconds after the need goes away (e.g. the dialog
  // closes just before the saved model shows up in the list), so the socket
  // doesn't drop and reopen in between.
  const wanted = localOrigins.size > 0 || !!testingOrigin;
  const [needed, setNeeded] = useState(wanted);
  if (wanted && !needed) setNeeded(true); // adjust during render, React's pattern for this
  useEffect(() => {
    if (wanted) return;
    const t = setTimeout(() => setNeeded(false), 5000);
    return () => clearTimeout(t);
  }, [wanted]);

  // The socket to the server.
  useEffect(() => {
    if (!needed) {
      useLocalBridgeStore.setState({ status: "off", modelReachable: null });
      return;
    }
    let ws: WebSocket | null = null;
    let stopped = false;
    let retry = 1000;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const inFlight = new Map<string, AbortController>();
    const setActive = () => useLocalBridgeStore.setState({ active: inFlight.size });

    const send = (msg: object) => {
      if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg));
    };

    async function relay(req: RelayRequest) {
      const origin = originOf(req.url);
      if (!origin || !allowed.current.has(origin)) {
        send({ type: "error", id: req.id, message: `Blocked: ${origin ?? req.url} isn't one of your local models` });
        return;
      }
      const controller = new AbortController();
      inFlight.set(req.id, controller);
      setActive();
      try {
        const body = req.body ? fromBase64(req.body) : undefined;
        const res = await fetch(req.url, {
          method: req.method,
          headers: req.headers,
          body: req.method === "GET" || req.method === "HEAD" ? undefined : body,
          signal: controller.signal,
        });
        useLocalBridgeStore.setState({ modelReachable: true });
        send({
          type: "start",
          id: req.id,
          status: res.status,
          headers: { "content-type": res.headers.get("content-type") ?? "application/json" },
        });
        if (res.body) {
          const reader = res.body.getReader();
          for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            if (value?.length) send({ type: "chunk", id: req.id, data: toBase64(value) });
          }
        }
        send({ type: "end", id: req.id });
      } catch (err) {
        if (controller.signal.aborted) return;
        useLocalBridgeStore.setState({ modelReachable: false });
        send({
          type: "error",
          id: req.id,
          message:
            `Can't reach your local model at ${origin}. Is it running, and does it allow this site? ` +
            `(${err instanceof Error ? err.message : "network error"})`,
        });
      } finally {
        inFlight.delete(req.id);
        setActive();
      }
    }

    async function connect() {
      if (stopped) return;
      useLocalBridgeStore.setState({ status: "connecting" });
      const { data } = await createClient().auth.getSession();
      const token = data.session?.access_token;
      if (!token || stopped) return;

      ws = new WebSocket(socketUrl());
      ws.onopen = () => ws?.send(JSON.stringify({ type: "auth", token }));
      ws.onmessage = (event) => {
        let msg: { type?: string; id?: string };
        try {
          msg = JSON.parse(String(event.data));
        } catch {
          return;
        }
        if (msg.type === "ready") {
          retry = 1000;
          useLocalBridgeStore.setState({ status: "connected" });
        } else if (msg.type === "request") {
          void relay(msg as RelayRequest);
        } else if (msg.type === "cancel" && msg.id) {
          inFlight.get(msg.id)?.abort();
        }
      };
      ws.onclose = () => {
        for (const c of inFlight.values()) c.abort();
        inFlight.clear();
        setActive();
        if (stopped) return;
        useLocalBridgeStore.setState({ status: "offline" });
        timer = setTimeout(connect, retry);
        retry = Math.min(retry * 2, 15_000);
      };
    }

    void connect();
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
      ws?.close();
      useLocalBridgeStore.setState({ status: "off", active: 0 });
    };
  }, [needed]);

  // Check now and then that the local model itself is running.
  useEffect(() => {
    if (localOrigins.size === 0) return;
    let cancelled = false;
    async function ping() {
      const results = await Promise.all(
        [...localOrigins].map((o) =>
          fetch(`${o}/v1/models`).then((r) => r.ok, () => false),
        ),
      );
      if (!cancelled) useLocalBridgeStore.setState({ modelReachable: results.every(Boolean) });
    }
    void ping();
    const id = setInterval(ping, PING_EVERY);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [localOrigins]);

  // Leaving mid-answer would cut the local model off.
  useEffect(() => {
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      if (useLocalBridgeStore.getState().active > 0) e.preventDefault();
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, []);
}
