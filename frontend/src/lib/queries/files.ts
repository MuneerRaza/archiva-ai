"use client";

import { useMemo } from "react";
import { useMutation, useMutationState, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api, resolveFileUrl } from "@/lib/api";
import type {
  DataResponse,
  FileItem,
} from "@/types/models";

interface FileDownloadResponse {
  url: string;
  expires_in: number;
}

export function useUpdateFile(workspaceId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      fileId,
      data,
    }: {
      fileId: string;
      data: { name?: string; folder_id?: string | null; move_to_root?: boolean };
    }) =>
      api.patch<DataResponse<FileItem>>(
        `/workspaces/${workspaceId}/files/${fileId}`,
        data,
      ),
    onSuccess: () => {
      toast.success("File updated");
      queryClient.invalidateQueries({
        queryKey: ["browse", workspaceId],
      });
    },
    onError: () => {
      toast.error("Failed to update file");
    },
  });
}

const DELETE_KEY = ["delete-items"];

export interface DeleteItems {
  fileIds: string[];
  folderIds: string[];
  /** For the toast, e.g. "report.pdf" or "3 items". */
  label: string;
}

/**
 * Delete files and folders together, with feedback the whole time: a
 * "Deleting…" toast that turns into the result, and rows marked through
 * useDeletingIds until the refreshed list no longer has them.
 */
export function useDeleteItems(workspaceId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: DELETE_KEY,
    mutationFn: async ({ fileIds, folderIds }: DeleteItems) => {
      await Promise.all([
        fileIds.length
          ? api.delete(`/workspaces/${workspaceId}/files`, { file_ids: fileIds })
          : null,
        ...folderIds.map((id) => api.delete(`/workspaces/${workspaceId}/folders/${id}`)),
      ]);
    },
    onMutate: ({ label }) => ({ toastId: toast.loading(`Deleting ${label}…`) }),
    onSuccess: async (_data, { label }, ctx) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["browse", workspaceId] }),
        queryClient.invalidateQueries({ queryKey: ["folders", workspaceId] }),
      ]);
      queryClient.invalidateQueries({ queryKey: ["processing-history", workspaceId] });
      toast.success(`Deleted ${label}`, { id: ctx?.toastId });
    },
    onError: (_err, { label }, ctx) => {
      // Some items may be gone even if one request failed.
      queryClient.invalidateQueries({ queryKey: ["browse", workspaceId] });
      toast.error(`Couldn't delete ${label}`, { id: ctx?.toastId });
    },
  });
}

/** Ids of files and folders being deleted right now. */
export function useDeletingIds(): Set<string> {
  const pending = useMutationState({
    filters: { mutationKey: DELETE_KEY, status: "pending" },
    select: (m) => m.state.variables as DeleteItems | undefined,
  });
  return useMemo(
    () => new Set(pending.flatMap((v) => (v ? [...v.fileIds, ...v.folderIds] : []))),
    [pending],
  );
}

export function useMoveFiles(workspaceId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      fileIds,
      targetFolderId,
    }: {
      fileIds: string[];
      targetFolderId: string | null;
    }) =>
      api.patch<DataResponse<{ moved: number }>>(
        `/workspaces/${workspaceId}/files/move`,
        { file_ids: fileIds, target_folder_id: targetFolderId },
      ),
    onSuccess: (_data, variables) => {
      toast.success(`Moved ${variables.fileIds.length} file(s)`);
      queryClient.invalidateQueries({
        queryKey: ["browse", workspaceId],
      });
    },
    onError: () => {
      toast.error("Failed to move files");
    },
  });
}

/** Short-lived signed link to the file's bytes (R2 presigned URL, or a
 *  signed local-storage URL in dev). Links last an hour, so refetch well
 *  before that. */
export function useFileDownloadUrl(
  workspaceId: string,
  fileId: string,
  { enabled = true }: { enabled?: boolean } = {},
) {
  return useQuery({
    queryKey: ["file-download", workspaceId, fileId],
    queryFn: () =>
      api.get<DataResponse<FileDownloadResponse>>(
        `/workspaces/${workspaceId}/files/${fileId}/download`,
      ),
    enabled,
    staleTime: 30 * 60 * 1000,
    refetchInterval: 45 * 60 * 1000,
    select: (res) => resolveFileUrl(res.data.url),
  });
}
