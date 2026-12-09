import { create } from "zustand";

export type FolderUploadPhase = "idle" | "checking" | "creating-folders" | "uploading" | "done";

export interface DuplicateItem {
  name: string;
  existingPath: string;
}

export type DuplicateChoice = "skip" | "keep" | "cancel";

/** One file on its way up. It leaves the list once uploaded (processing takes over). */
export interface UploadItem {
  key: string;
  file: File;
  /** Path inside the picked folder, e.g. "Reports/Q3", or "" */
  dir: string;
  folderId: string | null;
  archive: boolean;
  status: "waiting" | "uploading" | "failed";
  error?: string;
}

interface UploadState {
  folderPhase: FolderUploadPhase;
  total: number;
  done: number;
  failed: number;
  foldersTotal: number;
  foldersDone: number;
  abortController: AbortController | null;
  /** Files waiting, uploading, or failed. Failed ones stay until retried or dismissed. */
  items: UploadItem[];
  /** Set while the uploader waits for the user to decide about duplicates. */
  duplicatePrompt: { items: DuplicateItem[]; resolve: (c: DuplicateChoice) => void } | null;
}

interface UploadActions {
  start: (fileCount: number) => void;
  setTotal: (fileCount: number) => void;
  setFolderCount: (folderCount: number) => void;
  setPhase: (phase: FolderUploadPhase) => void;
  onFolderCreated: () => void;
  onFileUploaded: () => void;
  onFileFailed: () => void;
  addItems: (items: UploadItem[]) => void;
  setItem: (key: string, patch: Partial<UploadItem>) => void;
  removeItem: (key: string) => void;
  askDuplicates: (items: DuplicateItem[]) => Promise<DuplicateChoice>;
  answerDuplicates: (choice: DuplicateChoice) => void;
  cancelFolderUpload: () => void;
  reset: () => void;
}

const initialState: UploadState = {
  folderPhase: "idle",
  total: 0,
  done: 0,
  failed: 0,
  foldersTotal: 0,
  foldersDone: 0,
  abortController: null,
  items: [],
  duplicatePrompt: null,
};

const failedOnly = (items: UploadItem[]) => items.filter((i) => i.status === "failed");

export const useUploadStore = create<UploadState & UploadActions>((set, get) => ({
  ...initialState,

  start: (fileCount) =>
    set((s) => ({
      ...initialState,
      folderPhase: "checking",
      total: fileCount,
      abortController: new AbortController(),
      items: failedOnly(s.items),
    })),

  setTotal: (fileCount) => set({ total: fileCount }),
  setFolderCount: (folderCount) => set({ foldersTotal: folderCount, foldersDone: 0 }),
  setPhase: (phase) => set({ folderPhase: phase }),
  onFolderCreated: () => set((s) => ({ foldersDone: s.foldersDone + 1 })),
  onFileUploaded: () => set((s) => ({ done: s.done + 1 })),
  onFileFailed: () => set((s) => ({ failed: s.failed + 1 })),

  addItems: (items) => set((s) => ({ items: [...s.items, ...items] })),
  setItem: (key, patch) =>
    set((s) => ({ items: s.items.map((i) => (i.key === key ? { ...i, ...patch } : i)) })),
  removeItem: (key) => set((s) => ({ items: s.items.filter((i) => i.key !== key) })),

  askDuplicates: (items) =>
    new Promise<DuplicateChoice>((resolve) => set({ duplicatePrompt: { items, resolve } })),

  answerDuplicates: (choice) => {
    get().duplicatePrompt?.resolve(choice);
    set({ duplicatePrompt: null });
  },

  cancelFolderUpload: () => {
    const { abortController, duplicatePrompt } = get();
    duplicatePrompt?.resolve("cancel");
    abortController?.abort();
    set((s) => ({ ...initialState, items: failedOnly(s.items) }));
  },

  reset: () => set((s) => ({ ...initialState, items: failedOnly(s.items) })),
}));
