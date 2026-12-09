"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api } from "@/lib/api";
import { useUploadStore } from "@/stores/upload-store";
import type { DataResponse, ListResponse, ProcessingJob } from "@/types/models";

export function useProcessingStatus(
  workspaceId: string,
  fileId: string,
  { enabled = true }: { enabled?: boolean } = {},
) {
  return useQuery({
    enabled,
    queryKey: ["processing", workspaceId, fileId],
    queryFn: () =>
      api.get<DataResponse<ProcessingJob>>(
        `/workspaces/${workspaceId}/files/${fileId}/processing`,
      ),
    select: (res) => res.data,
    retry: false,
  });
}

interface ReprocessParams {
  fileId: string;
  steps?: string[];
}

export function useReprocess(workspaceId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ fileId, steps }: ReprocessParams) =>
      api.post<DataResponse<{ status: string; file_id: string }>>(
        `/workspaces/${workspaceId}/files/${fileId}/reprocess`,
        steps ? { steps } : undefined,
      ),
    onSuccess: (_data, { fileId }) => {
      queryClient.invalidateQueries({
        queryKey: ["processing", workspaceId, fileId],
      });
      queryClient.invalidateQueries({
        queryKey: ["file-detail", workspaceId, fileId],
      });
      queryClient.invalidateQueries({
        queryKey: ["browse", workspaceId],
      });
      queryClient.invalidateQueries({
        queryKey: ["processing-history", workspaceId],
      });
    },
    onError: () => {
      toast.error("Failed to start reprocessing");
    },
  });
}

export function useProcessingHistory(workspaceId: string) {
  return useQuery({
    queryKey: ["processing-history", workspaceId],
    queryFn: () =>
      api.get<ListResponse<ProcessingJob>>(
        `/workspaces/${workspaceId}/processing/history?limit=300&latest_per_file=true`,
      ),
    select: (res) => res.data,
    // Always current when a page opens, not up to 30s old.
    staleTime: 0,
    // Fast while uploading or processing; slower when idle, but never stop,
    // so files uploaded elsewhere still show up.
    refetchInterval: (query) => {
      const phase = useUploadStore.getState().folderPhase;
      if (phase !== "idle" && phase !== "done") return 2000;
      const jobs = query.state.data?.data;
      const active = jobs?.some((j) => j.status === "queued" || j.status === "running");
      return active ? 2500 : 10000;
    },
  });
}
