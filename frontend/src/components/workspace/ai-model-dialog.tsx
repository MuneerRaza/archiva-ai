"use client";

import { useEffect, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Search,
  Wifi,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { originOf, useLocalBridgeStore } from "@/hooks/use-local-bridge";
import { useCreateAIModel, useUpdateAIModel, useTestAIModel } from "@/lib/queries/ai-models";
import type { AIModel, AIModelType, LLMProvider } from "@/types/models";

const PROVIDERS: { value: LLMProvider; label: string }[] = [
  { value: "local", label: "On my computer (local)" },
  { value: "ollama", label: "Ollama" },
  { value: "vllm", label: "vLLM" },
  { value: "openai", label: "OpenAI" },
  { value: "anthropic", label: "Anthropic" },
  { value: "gemini", label: "Gemini" },
  { value: "groq", label: "Groq" },
  { value: "openrouter", label: "OpenRouter" },
];

const MODEL_TYPES: { value: AIModelType; label: string }[] = [
  { value: "llm", label: "LLM" },
  { value: "transcription", label: "Transcription" },
];

const DEFAULT_BASE_URLS: Record<string, string> = {
  local: "http://localhost:11434",
  ollama: "http://localhost:11434",
  vllm: "http://localhost:8001",
};

const NEEDS_BASE_URL = new Set(["local", "ollama", "vllm"]);
const NEEDS_API_KEY = new Set(["openai", "anthropic", "gemini", "groq", "openrouter"]);
/** Self-hosted servers usually need no key, but some do (Ollama Cloud: https://ollama.com). */
const OPTIONAL_API_KEY = new Set(["local", "ollama", "vllm"]);

interface AIModelDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  editModel?: AIModel;
}

export function AIModelDialog({ open, onOpenChange, editModel }: AIModelDialogProps) {
  const isEditing = !!editModel;
  const createModel = useCreateAIModel();
  const updateModel = useUpdateAIModel();
  const testModel = useTestAIModel();

  const [label, setLabel] = useState("");
  const [modelType, setModelType] = useState<AIModelType>("llm");
  const [provider, setProvider] = useState<LLMProvider>("ollama");
  const [model, setModel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [contextLength, setContextLength] = useState<string>("");
  const [capabilities, setCapabilities] = useState<string[]>([]);
  const [testStatus, setTestStatus] = useState<"idle" | "testing" | "success" | "failed">("idle");
  const [testError, setTestError] = useState<string | null>(null);
  const [found, setFound] = useState<string[] | null>(null);
  const [finding, setFinding] = useState(false);
  const [findError, setFindError] = useState<string | null>(null);
  const isLocal = provider === "local";

  // While setting up a local model, let this tab reach it so "Test" works
  // end to end (server -> this tab -> the model).
  const setTestingOrigin = useLocalBridgeStore((s) => s.setTestingOrigin);
  useEffect(() => {
    setTestingOrigin(open && isLocal ? originOf(baseUrl || DEFAULT_BASE_URLS.local) : null);
    return () => setTestingOrigin(null);
  }, [open, isLocal, baseUrl, setTestingOrigin]);

  async function findLocalModels() {
    setFinding(true);
    setFindError(null);
    setFound(null);
    const base = (baseUrl || DEFAULT_BASE_URLS.local).replace(/\/+$/, "").replace(/\/v1$/, "");
    try {
      const res = await fetch(`${base}/v1/models`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const body = (await res.json()) as { data?: { id: string }[] };
      const ids = (body.data ?? []).map((m) => m.id);
      setFound(ids);
      if (ids.length === 1 && !model) setModel(ids[0]);
    } catch {
      setFindError(
        `Couldn't reach ${base} from this browser. Check the model app is running and allows this site (see below).`,
      );
    } finally {
      setFinding(false);
    }
  }

  useEffect(() => {
    if (open) {
      if (editModel) {
        setLabel(editModel.label);
        setModelType(editModel.model_type);
        setProvider(editModel.provider);
        setModel(editModel.model);
        setBaseUrl(editModel.base_url);
        setApiKey("");
        setContextLength(editModel.context_length ? String(editModel.context_length) : "");
        setCapabilities(editModel.capabilities);
      } else {
        setLabel("");
        setModelType("llm");
        setProvider("ollama");
        setModel("");
        setBaseUrl(DEFAULT_BASE_URLS["ollama"] ?? "");
        setApiKey("");
        setContextLength("");
        setCapabilities([]);
      }
      setTestStatus("idle");
      setTestError(null);
      setFound(null);
      setFindError(null);
    }
  }, [open, editModel]);

  function handleProviderChange(v: string) {
    const p = v as LLMProvider;
    setProvider(p);
    if (p === "local") setModelType("llm");
    setFound(null);
    setFindError(null);
    setBaseUrl(DEFAULT_BASE_URLS[p] ?? "");
    setApiKey("");
    setTestStatus("idle");
    setTestError(null);
  }

  async function handleTest() {
    setTestStatus("testing");
    setTestError(null);
    testModel.mutate(
      {
        model_type: modelType,
        provider,
        model,
        base_url: baseUrl || DEFAULT_BASE_URLS[provider] || "",
        api_key: apiKey || undefined,
        model_id: isEditing && !apiKey ? editModel.id : undefined,
      },
      {
        onSuccess: (res) => {
          if (res.data.success) {
            setTestStatus("success");
            if (res.data.capabilities.length > 0) {
              setCapabilities(res.data.capabilities);
            }
          } else {
            setTestStatus("failed");
            setTestError(res.data.error);
          }
        },
        onError: () => {
          setTestStatus("failed");
          setTestError("Failed to reach the server");
        },
      },
    );
  }

  function handleSave() {
    const parsedCtx = contextLength ? parseInt(contextLength, 10) : null;
    const ctxValue = parsedCtx && !isNaN(parsedCtx) && parsedCtx > 0 ? parsedCtx : null;

    if (isEditing) {
      updateModel.mutate(
        {
          id: editModel.id,
          label,
          model_type: modelType,
          provider,
          model,
          base_url: baseUrl,
          ...(apiKey ? { api_key: apiKey } : {}),
          capabilities,
          context_length: ctxValue,
        },
        { onSuccess: () => onOpenChange(false) },
      );
    } else {
      createModel.mutate(
        {
          label,
          model_type: modelType,
          provider,
          model,
          base_url: baseUrl,
          api_key: apiKey || undefined,
          capabilities,
          context_length: ctxValue,
        },
        { onSuccess: () => onOpenChange(false) },
      );
    }
  }

  const showBaseUrl = NEEDS_BASE_URL.has(provider);
  const showApiKey = NEEDS_API_KEY.has(provider) || OPTIONAL_API_KEY.has(provider);
  const canSave = label.trim() && model.trim();
  const saving = createModel.isPending || updateModel.isPending;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex max-h-[90vh] flex-col sm:max-w-[480px]">
        <DialogHeader>
          <DialogTitle>{isEditing ? "Edit Model" : "Add Model"}</DialogTitle>
        </DialogHeader>

        <div className="-mx-6 min-h-0 flex-1 space-y-4 overflow-y-auto px-6 py-2">
          <div className="space-y-2">
            <Label>Label</Label>
            <Input
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              placeholder="e.g. Ollama Qwen 14B"
            />
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-2">
              <Label>Type</Label>
              <Select value={modelType} onValueChange={(v) => setModelType(v as AIModelType)} disabled={isLocal}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {MODEL_TYPES.map((t) => (
                    <SelectItem key={t.value} value={t.value}>
                      {t.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label>Provider</Label>
              <Select value={provider} onValueChange={handleProviderChange}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {PROVIDERS.map((p) => (
                    <SelectItem key={p.value} value={p.value}>
                      {p.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          {isLocal && <LocalModelNotice />}

          {showBaseUrl && (
            <div className="space-y-2">
              <Label>Base URL</Label>
              <Input
                value={baseUrl}
                onChange={(e) => { setBaseUrl(e.target.value); setTestStatus("idle"); }}
                placeholder={DEFAULT_BASE_URLS[provider] ?? ""}
              />
            </div>
          )}

          <div className="space-y-2">
            <Label>Model</Label>
            <div className="flex gap-2">
              <Input
                value={model}
                onChange={(e) => { setModel(e.target.value); setTestStatus("idle"); }}
                placeholder={isLocal ? "e.g. gemma3:4b, qwen3:8b" : showApiKey ? "e.g. gpt-4o, claude-sonnet-4-5" : "e.g. qwen2.5:14b"}
              />
              {isLocal && (
                <Button variant="outline" size="sm" className="h-9 shrink-0" onClick={findLocalModels} disabled={finding}>
                  {finding ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Search className="mr-1.5 h-3.5 w-3.5" />}
                  Find models
                </Button>
              )}
            </div>
            {found && (
              found.length === 0 ? (
                <p className="text-[11px] text-muted-foreground">The server is running but has no models. Download one first (e.g. <code>ollama pull gemma3</code>).</p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {found.map((id) => (
                    <button
                      key={id}
                      onClick={() => { setModel(id); if (!label) setLabel(`${id} (local)`); setTestStatus("idle"); }}
                      className={`rounded-md border px-2 py-0.5 text-[11px] transition-colors ${model === id ? "border-primary/50 bg-primary/10 text-foreground" : "border-[var(--overlay-8)] text-muted-foreground hover:text-foreground"}`}
                    >
                      {id}
                    </button>
                  ))}
                </div>
              )
            )}
            {findError && <p className="text-[11px] text-destructive">{findError}</p>}
          </div>

          {showApiKey && (
            <div className="space-y-2">
              <Label>API Key{OPTIONAL_API_KEY.has(provider) ? " (optional)" : ""}</Label>
              <Input
                type="password"
                value={apiKey}
                onChange={(e) => { setApiKey(e.target.value); setTestStatus("idle"); }}
                placeholder={isEditing && editModel.has_api_key ? "Leave blank to keep current" : "sk-..."}
              />
            </div>
          )}

          {modelType === "llm" && (
            <div className="space-y-2">
              <Label>Context Length (tokens)</Label>
              <Input
                type="number"
                value={contextLength}
                onChange={(e) => setContextLength(e.target.value)}
                placeholder="e.g. 8192, 32768, 131072"
              />
              <p className="text-[11px] text-muted-foreground">
                Max tokens the model can handle. Used to optimize how much document content the agent reads per call.
              </p>
            </div>
          )}

          {/* Test + capabilities */}
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              {capabilities.length > 0 && capabilities.map((cap) => (
                <Badge key={cap} variant="secondary" className="text-[11px]">
                  {cap}
                </Badge>
              ))}
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={handleTest}
              disabled={!model.trim() || testStatus === "testing"}
            >
              {testStatus === "testing" ? (
                <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />
              ) : testStatus === "success" ? (
                <CheckCircle2 className="mr-2 h-3.5 w-3.5 text-green-500" />
              ) : testStatus === "failed" ? (
                <AlertCircle className="mr-2 h-3.5 w-3.5 text-destructive" />
              ) : (
                <Wifi className="mr-2 h-3.5 w-3.5" />
              )}
              Test Connection
            </Button>
          </div>

          {testStatus === "failed" && testError && (
            <div className="flex items-start gap-2 rounded-md bg-destructive/10 px-3 py-2">
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-destructive" />
              <p className="text-[12px] text-destructive">{testError}</p>
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={handleSave} disabled={!canSave || saving}>
            {saving && <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />}
            {isEditing ? "Save" : "Add Model"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** What a local model needs, shown when adding one. */
function LocalModelNotice() {
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  return (
    <div className="space-y-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2.5 text-[12px] leading-relaxed">
      <p className="flex items-start gap-2 font-medium text-amber-300">
        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
        Keep an Archiva tab open while you use this model.
      </p>
      <p className="text-muted-foreground">
        The model runs on your computer, with no API key or usage costs. Archiva reaches it through
        your open browser tab, so chats and file processing that use it only work while a tab is open.
        Files processed while no tab is open are retried when you come back.
      </p>
      <details className="text-muted-foreground">
        <summary className="cursor-pointer text-foreground">Setup help</summary>
      <ul className="mt-1 list-disc space-y-0.5 pl-4">
        <li>
          <span className="text-foreground">Ollama:</span> allow this site, then restart Ollama:{" "}
          <code className="break-all rounded bg-[var(--overlay-6)] px-1">launchctl setenv OLLAMA_ORIGINS &quot;{origin}&quot;</code>{" "}
          (Mac) or set <code>OLLAMA_ORIGINS={origin}</code>.
        </li>
        <li>
          <span className="text-foreground">LM Studio:</span> turn on &quot;Enable CORS&quot; in the server settings. Base URL{" "}
          <code>http://localhost:1234</code>.
        </li>
        <li>
          <span className="text-foreground">llama-server:</span> works as is. Base URL{" "}
          <code>http://localhost:8080</code>.
        </li>
        <li>If your browser asks to allow access to devices on your local network, allow it.</li>
      </ul>
      </details>
    </div>
  );
}
