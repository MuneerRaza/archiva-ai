"use client";

/**
 * One upload path for everything: picked files, a picked folder, or a drop
 * of files and folders together.
 *
 * 1. checking: hash each file (SHA-256) and ask the server which ones the
 *    workspace already has; if any, ask the user to skip them or keep both
 * 2. archives (.zip, .tar, .tar.gz, .tgz) go to the server, which unpacks them
 *    into a folder, keeping their structure
 * 3. other files: create their folders, then upload 4 at a time
 */

import { type QueryClient, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api } from "@/lib/api";
import { type UploadItem, useUploadStore } from "@/stores/upload-store";
import type { DataResponse, FileItem, Folder } from "@/types/models";

const ARCHIVE_RE = /\.(zip|tar|tar\.gz|tgz)$/i;
const HASH_LIMIT = 200 * 1024 * 1024; // hashing needs the file in memory
// Browsers open at most 6 connections to one server over HTTP/1.1. Keep 2
// free so the file list and Activity can refresh while big files upload.
const UPLOAD_CONCURRENCY = 4;

interface DuplicateMatch {
  hash: string;
  file_id: string;
  path: string;
}

interface ArchiveResult {
  folder_name: string;
  files_created: number;
  duplicates_skipped: number;
}

interface UploadSummary {
  uploaded: number;
  failed: number;
  duplicatesSkipped: number;
  archives: ArchiveResult[];
  cancelled: boolean;
}

/** Path inside the picked/dropped folder, e.g. "Reports/Q3/board.pdf", or "" for a loose file. */
function relativeDir(file: File): string {
  const rel = file.webkitRelativePath;
  return rel ? rel.split("/").slice(0, -1).join("/") : "";
}

async function sha256(file: File): Promise<string | null> {
  if (file.size > HASH_LIMIT || !crypto?.subtle) return null;
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function ensureFolders(
  workspaceId: string,
  dirs: string[],
  baseFolderId: string | null,
  signal: AbortSignal,
): Promise<Map<string, string>> {
  const all = new Set<string>();
  for (const dir of dirs) {
    const parts = dir.split("/");
    for (let i = 1; i <= parts.length; i++) all.add(parts.slice(0, i).join("/"));
  }
  const byDepth = [...all].sort((a, b) => a.split("/").length - b.split("/").length);
  const ids = new Map<string, string>();
  useUploadStore.getState().setFolderCount(byDepth.length);
  for (const dir of byDepth) {
    if (signal.aborted) break;
    const cut = dir.lastIndexOf("/");
    const parentId = cut === -1 ? baseFolderId : (ids.get(dir.slice(0, cut)) ?? baseFolderId);
    const res = await api.post<DataResponse<Folder>>(`/workspaces/${workspaceId}/folders/ensure`, {
      name: dir.slice(cut + 1),
      parent_id: parentId,
    });
    ids.set(dir, res.data.id);
    useUploadStore.getState().onFolderCreated();
  }
  return ids;
}

async function uploadOne(workspaceId: string, file: File, folderId: string | null, signal: AbortSignal) {
  const form = new FormData();
  form.append("file", file);
  if (folderId) form.append("folder_id", folderId);
  await api.upload<DataResponse<FileItem>>(`/workspaces/${workspaceId}/files`, form, signal);
}

async function importArchive(
  workspaceId: string,
  file: File,
  folderId: string | null,
  onDuplicate: "skip" | "keep",
  signal: AbortSignal,
): Promise<ArchiveResult> {
  const form = new FormData();
  form.append("file", file);
  if (folderId) form.append("folder_id", folderId);
  form.append("on_duplicate", onDuplicate);
  const res = await api.upload<DataResponse<ArchiveResult>>(
    `/workspaces/${workspaceId}/files/archive`,
    form,
    signal,
  );
  return res.data;
}

function newItem(file: File, folderId: string | null, archive: boolean): UploadItem {
  return { key: crypto.randomUUID(), file, dir: relativeDir(file), folderId, archive, status: "waiting" };
}

function errorText(err: unknown): string {
  return err instanceof Error && err.message ? err.message : "Upload failed";
}

/**
 * Refresh the file list and Activity shortly after a file lands, at most
 * about once a second, so both fill in live during a big upload.
 */
let refreshTimer: ReturnType<typeof setTimeout> | null = null;
function refreshSoon(queryClient: QueryClient, workspaceId: string) {
  if (refreshTimer) return;
  refreshTimer = setTimeout(() => {
    refreshTimer = null;
    queryClient.invalidateQueries({ queryKey: ["processing-history", workspaceId] });
    queryClient.invalidateQueries({ queryKey: ["browse", workspaceId] });
  }, 800);
}

/** Upload a failed file again, into the folder it was meant for. */
export function useRetryUpload(workspaceId: string) {
  const queryClient = useQueryClient();
  return async (item: UploadItem) => {
    const store = useUploadStore.getState();
    store.setItem(item.key, { status: "uploading", error: undefined });
    try {
      if (item.archive) {
        await importArchive(workspaceId, item.file, item.folderId, "skip", new AbortController().signal);
        queryClient.invalidateQueries({ queryKey: ["folders", workspaceId] });
      } else {
        await uploadOne(workspaceId, item.file, item.folderId, new AbortController().signal);
      }
      useUploadStore.getState().removeItem(item.key);
      refreshSoon(queryClient, workspaceId);
    } catch (err) {
      useUploadStore.getState().setItem(item.key, { status: "failed", error: errorText(err) });
    }
  };
}

export function useUploader(workspaceId: string, baseFolderId: string | null) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationKey: ["upload-folder"],
    mutationFn: async (files: File[]): Promise<UploadSummary> => {
      const store = useUploadStore.getState();
      store.start(files.length);
      const signal = useUploadStore.getState().abortController!.signal;
      const summary: UploadSummary = { uploaded: 0, failed: 0, duplicatesSkipped: 0, archives: [], cancelled: false };

      // 1. Duplicates
      const archives = files.filter((f) => ARCHIVE_RE.test(f.name));
      let regular = files.filter((f) => !ARCHIVE_RE.test(f.name));
      const hashes = await Promise.all(regular.map(sha256));
      const known = hashes.filter((h): h is string => !!h);
      let onDuplicate: "skip" | "keep" = "skip";
      if (known.length) {
        const res = await api.post<DataResponse<DuplicateMatch[]>>(
          `/workspaces/${workspaceId}/files/duplicates`,
          { hashes: [...new Set(known)] },
        );
        const existing = new Map(res.data.map((d) => [d.hash, d.path]));
        const dupes = regular
          .map((file, i) => ({ file, path: existing.get(hashes[i] ?? "") }))
          .filter((d): d is { file: File; path: string } => !!d.path);
        if (dupes.length) {
          const choice = await useUploadStore.getState().askDuplicates(
            dupes.map((d) => ({ name: d.file.webkitRelativePath || d.file.name, existingPath: d.path })),
          );
          if (choice === "cancel") {
            return { ...summary, cancelled: true };
          }
          onDuplicate = choice;
          if (choice === "skip") {
            const skip = new Set(dupes.map((d) => d.file));
            regular = regular.filter((f) => !skip.has(f));
            summary.duplicatesSkipped += dupes.length;
            useUploadStore.getState().setTotal(regular.length + archives.length);
          }
        }
      }
      if (signal.aborted) return { ...summary, cancelled: true };

      // 2. Folders, then files (a few at a time), then archives
      store.setPhase("creating-folders");
      const folderIds = await ensureFolders(
        workspaceId,
        [...new Set(regular.map(relativeDir).filter(Boolean))],
        baseFolderId,
        signal,
      );
      useUploadStore.getState().setPhase("uploading");
      const folderOf = (file: File) => {
        const dir = relativeDir(file);
        return dir ? (folderIds.get(dir) ?? baseFolderId) : baseFolderId;
      };
      const items: UploadItem[] = [
        ...regular.map((file) => newItem(file, folderOf(file), false)),
        ...archives.map((file) => newItem(file, baseFolderId, true)),
      ];
      useUploadStore.getState().addItems(items);

      const send = async (item: UploadItem) => {
        const store = useUploadStore.getState();
        store.setItem(item.key, { status: "uploading" });
        try {
          if (item.archive) {
            const res = await importArchive(workspaceId, item.file, item.folderId, onDuplicate, signal);
            summary.archives.push(res);
            summary.duplicatesSkipped += res.duplicates_skipped;
          } else {
            await uploadOne(workspaceId, item.file, item.folderId, signal);
            summary.uploaded++;
          }
          store.removeItem(item.key);
          store.onFileUploaded();
          refreshSoon(queryClient, workspaceId);
        } catch (err) {
          if (signal.aborted) return;
          summary.failed++;
          store.setItem(item.key, { status: "failed", error: errorText(err) });
          store.onFileFailed();
        }
      };

      // Regular files a few at a time, then archives one by one (the server unpacks them).
      const queue = items.filter((i) => !i.archive);
      let next = 0;
      const worker = async () => {
        while (next < queue.length && !signal.aborted) await send(queue[next++]);
      };
      await Promise.all(Array.from({ length: Math.min(UPLOAD_CONCURRENCY, queue.length) }, worker));
      for (const item of items.filter((i) => i.archive)) {
        if (signal.aborted) break;
        await send(item);
      }
      return { ...summary, cancelled: signal.aborted };
    },
    onSuccess: (s) => {
      queryClient.invalidateQueries({ queryKey: ["browse", workspaceId] });
      queryClient.invalidateQueries({ queryKey: ["folders", workspaceId] });
      const parts: string[] = [];
      if (s.uploaded) parts.push(`${s.uploaded} file${s.uploaded > 1 ? "s" : ""} uploaded`);
      for (const a of s.archives) {
        if (a.files_created) parts.push(`${a.files_created} from ${a.folder_name}`);
      }
      if (s.duplicatesSkipped) parts.push(`${s.duplicatesSkipped} already there, skipped`);
      if (s.failed) parts.push(`${s.failed} failed`);
      const text = parts.join(" · ") || "Nothing new to upload";
      if (s.cancelled) toast.info(`Upload stopped. ${text}`);
      else if (s.failed) toast.warning(text);
      else toast.success(text);
    },
    onError: (err) => {
      toast.error(err instanceof Error ? err.message : "Upload failed");
    },
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ["processing-history", workspaceId] });
      useUploadStore.getState().reset();
    },
  });
}
