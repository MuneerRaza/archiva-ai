"use client";

import { useRef, useState } from "react";
import { FileArchive, FolderUp, Upload } from "lucide-react";

import { filesFromDrop } from "@/components/files/drop-zone";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

interface UploadDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Where the files go, shown to the user. */
  destination: string;
  onFiles: (files: File[]) => void;
}

/**
 * The upload window: drop files and folders, or pick them. A browser picker
 * opens either files or a folder, never both, so there are two buttons.
 * Each button opens its picker in the same click, which browsers require.
 */
export function UploadDialog({ open, onOpenChange, destination, onFiles }: UploadDialogProps) {
  const filesRef = useRef<HTMLInputElement>(null);
  const folderRef = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);

  function send(files: File[]) {
    if (files.length === 0) return;
    onOpenChange(false);
    onFiles(files);
  }

  function picked(e: React.ChangeEvent<HTMLInputElement>) {
    const list = e.target.files;
    if (list) send(Array.from(list));
    e.target.value = "";
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Upload</DialogTitle>
          <DialogDescription>
            To <span className="font-medium text-foreground">{destination}</span>
          </DialogDescription>
        </DialogHeader>

        <div
          onDragEnter={(e) => {
            e.preventDefault();
            setOver(true);
          }}
          onDragOver={(e) => e.preventDefault()}
          onDragLeave={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false);
          }}
          onDrop={async (e) => {
            e.preventDefault();
            e.stopPropagation(); // the page's own drop zone sits behind this window
            setOver(false);
            send(await filesFromDrop(e.dataTransfer));
          }}
          className={cn(
            "flex flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors",
            over ? "border-primary bg-primary/5" : "border-[var(--overlay-15)]",
          )}
        >
          <Upload className={cn("h-9 w-9", over ? "text-primary" : "text-muted-foreground")} />
          <div>
            <p className="text-[15px] font-medium">Drop files or folders here</p>
            <p className="mt-1 text-[13px] text-muted-foreground">
              Any number, any mix. Folders keep their structure.
            </p>
          </div>
          <div className="mt-1 flex flex-wrap justify-center gap-2">
            <Button onClick={() => filesRef.current?.click()}>
              <Upload className="mr-1.5 h-4 w-4" />
              Choose files
            </Button>
            <Button variant="outline" onClick={() => folderRef.current?.click()}>
              <FolderUp className="mr-1.5 h-4 w-4" />
              Choose a folder
            </Button>
          </div>
        </div>

        <p className="flex items-start gap-2 text-[12px] text-muted-foreground">
          <FileArchive className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          Zip and tar archives unpack into a folder. Files you already have are detected, and you
          choose whether to skip them.
        </p>

        <input ref={filesRef} type="file" multiple className="hidden" onChange={picked} />
        <input
          ref={(el) => {
            folderRef.current = el;
            if (el) el.setAttribute("webkitdirectory", "");
          }}
          type="file"
          multiple
          className="hidden"
          onChange={picked}
        />
      </DialogContent>
    </Dialog>
  );
}
