"use client";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { useUploadStore } from "@/stores/upload-store";

const SHOWN = 6;

/** Asks what to do when files being uploaded already exist in the workspace. */
export function DuplicateDialog() {
  const prompt = useUploadStore((s) => s.duplicatePrompt);
  const answer = useUploadStore((s) => s.answerDuplicates);
  if (!prompt) return null;

  const n = prompt.items.length;
  return (
    <AlertDialog open onOpenChange={(open) => !open && answer("cancel")}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>
            {n === 1 ? "This file is already in the workspace" : `${n} files are already in the workspace`}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {n === 1
              ? "It has the same content as a file you already uploaded. Skip it, or upload it again as a copy."
              : "They have the same content as files you already uploaded. Skip them, or upload them again as copies."}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <ul className="max-h-48 space-y-1.5 overflow-y-auto text-[13px]">
          {prompt.items.slice(0, SHOWN).map((d) => (
            <li key={d.name} className="flex flex-col">
              <span className="truncate font-medium">{d.name}</span>
              <span className="truncate text-muted-foreground">already at {d.existingPath}</span>
            </li>
          ))}
          {n > SHOWN && <li className="text-muted-foreground">and {n - SHOWN} more</li>}
        </ul>
        <AlertDialogFooter>
          <AlertDialogCancel onClick={() => answer("cancel")}>Cancel upload</AlertDialogCancel>
          <AlertDialogAction variant="outline" onClick={() => answer("keep")}>
            Upload copies
          </AlertDialogAction>
          <AlertDialogAction onClick={() => answer("skip")}>
            Skip {n === 1 ? "it" : "them"}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
