import { create } from "zustand";

export type FolderUploadPhase = "idle" | "checking" | "creating-folders" | "uploading" | "done";

export interface DuplicateItem {
  name: string;
  existingPath: string;
}

export type DuplicateChoice = "skip" | "keep" | "cancel";

interface UploadState {
  folderPhase: FolderUploadPhase;
  total: number;
  done: number;
  failed: number;
  foldersTotal: number;
  foldersDone: number;
  abortController: AbortController | null;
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
  duplicatePrompt: null,
};

export const useUploadStore = create<UploadState & UploadActions>((set, get) => ({
  ...initialState,

  start: (fileCount) =>
    set({ ...initialState, folderPhase: "checking", total: fileCount, abortController: new AbortController() }),

  setTotal: (fileCount) => set({ total: fileCount }),
  setFolderCount: (folderCount) => set({ foldersTotal: folderCount, foldersDone: 0 }),
  setPhase: (phase) => set({ folderPhase: phase }),
  onFolderCreated: () => set((s) => ({ foldersDone: s.foldersDone + 1 })),
  onFileUploaded: () => set((s) => ({ done: s.done + 1 })),
  onFileFailed: () => set((s) => ({ failed: s.failed + 1 })),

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
    set({ ...initialState });
  },

  reset: () => set({ ...initialState }),
}));
