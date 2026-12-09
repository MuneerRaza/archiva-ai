"use client";

import { useCallback, useRef, useState } from "react";
import { Upload } from "lucide-react";

import { useUploader } from "@/hooks/use-uploader";
import { useFileBrowserStore } from "@/stores/file-browser-store";

interface DropZoneProps {
  workspaceId: string;
  children: React.ReactNode;
}

/** Recursively read all files from a FileSystemDirectoryEntry. */
function readDirectoryFiles(
  entry: FileSystemDirectoryEntry,
  basePath: string,
): Promise<File[]> {
  return new Promise((resolve) => {
    const reader = entry.createReader();
    const allFiles: File[] = [];

    function readBatch(): void {
      reader.readEntries(async (entries) => {
        if (entries.length === 0) {
          resolve(allFiles);
          return;
        }
        for (const child of entries) {
          if (child.isFile) {
            const file = await new Promise<File>((res) =>
              (child as FileSystemFileEntry).file(res),
            );
            // Construct a new File with webkitRelativePath set via the path
            const withPath = new File([file], file.name, { type: file.type });
            Object.defineProperty(withPath, "webkitRelativePath", {
              value: `${basePath}/${file.name}`,
              writable: false,
            });
            allFiles.push(withPath);
          } else if (child.isDirectory) {
            const subFiles = await readDirectoryFiles(
              child as FileSystemDirectoryEntry,
              `${basePath}/${child.name}`,
            );
            allFiles.push(...subFiles);
          }
        }
        // readEntries may return results in batches
        readBatch();
      });
    }

    readBatch();
  });
}

/**
 * Every file in a drop, with folder paths kept (webkitRelativePath).
 * Reads the DataTransfer synchronously first: it's emptied as soon as the
 * drop handler awaits anything.
 */
export async function filesFromDrop(dt: DataTransfer): Promise<File[]> {
  const items = Array.from(dt.items ?? []);
  const looseFiles: File[] = [];
  const folders: FileSystemDirectoryEntry[] = [];
  if (items.length > 0) {
    for (const item of items) {
      const entry = item.webkitGetAsEntry?.();
      if (entry?.isDirectory) {
        folders.push(entry as FileSystemDirectoryEntry);
      } else {
        const file = item.getAsFile();
        if (file) looseFiles.push(file);
      }
    }
  } else {
    looseFiles.push(...Array.from(dt.files));
  }
  const folderFiles = (await Promise.all(folders.map((dir) => readDirectoryFiles(dir, dir.name)))).flat();
  return [...looseFiles, ...folderFiles];
}

export function DropZone({ workspaceId, children }: DropZoneProps) {
  const [isDragging, setIsDragging] = useState(false);
  const { currentFolderId } = useFileBrowserStore();
  const uploader = useUploader(workspaceId, currentFolderId);
  const dragCounter = useRef(0);

  const handleDragEnter = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    dragCounter.current++;
    if (e.dataTransfer.types.includes("Files")) {
      setIsDragging(true);
    }
  }, []);

  const handleDragLeave = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    dragCounter.current--;
    if (dragCounter.current === 0) {
      setIsDragging(false);
    }
  }, []);

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
  }, []);

  const handleDrop = useCallback(
    async (e: React.DragEvent) => {
      e.preventDefault();
      setIsDragging(false);
      dragCounter.current = 0;

      const all = await filesFromDrop(e.dataTransfer);
      if (all.length > 0) uploader.mutate(all);
    },
    [uploader],
  );

  return (
    <div
      className="relative flex min-h-0 flex-1 flex-col"
      onDragEnter={handleDragEnter}
      onDragLeave={handleDragLeave}
      onDragOver={handleDragOver}
      onDrop={handleDrop}
    >
      {children}

      {isDragging && (
        <div className="absolute inset-0 z-40 flex items-center justify-center rounded-lg border-2 border-dashed border-primary/50 bg-primary/5 backdrop-blur-sm">
          <div className="flex flex-col items-center gap-2">
            <Upload className="h-8 w-8 text-primary" />
            <p className="text-sm font-medium text-primary">
              Drop files or folders to upload
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
