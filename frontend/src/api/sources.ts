import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { unwrap } from "@/api/runs";
import type { components } from "@/api/schema";
import { api } from "@/lib/http";

export type Source = components["schemas"]["SourceOut"];
export type SnapshotView = components["schemas"]["SnapshotOut"];
export type Paragraph = components["schemas"]["ParagraphOut"];
export type FetchResult = components["schemas"]["FetchResultOut"];
export type RetrievalSettings = components["schemas"]["RetrievalSettingsOut"];
export type RetrievalSettingsIn = components["schemas"]["RetrievalSettingsIn"];

export function useRunSources(runId: string) {
  return useQuery({
    queryKey: ["sources", runId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/runs/{run_id}/sources", { params: { path: { run_id: runId } } })),
  });
}

export function useSnapshot(runId: string, snapshotId: string | null) {
  return useQuery({
    queryKey: ["snapshot", runId, snapshotId],
    enabled: snapshotId !== null,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/runs/{run_id}/snapshots/{snapshot_id}", {
          params: { path: { run_id: runId, snapshot_id: snapshotId ?? "" } },
        }),
      ),
  });
}

export function useParagraphs(runId: string, snapshotId: string | null) {
  return useQuery({
    queryKey: ["paragraphs", runId, snapshotId],
    enabled: snapshotId !== null,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/runs/{run_id}/snapshots/{snapshot_id}/paragraphs", {
          params: { path: { run_id: runId, snapshot_id: snapshotId ?? "" } },
        }),
      ),
  });
}

export function useFetchSources(runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (urls: string[]) =>
      unwrap(
        api.POST("/api/v1/runs/{run_id}/sources", {
          params: { path: { run_id: runId } },
          body: { urls },
        }),
      ),
    onSuccess: () =>
      Promise.all([
        qc.invalidateQueries({ queryKey: ["sources", runId] }),
        qc.invalidateQueries({ queryKey: ["retrieval", runId] }),
      ]),
  });
}

export function useRetrievalSettings(runId: string) {
  return useQuery({
    queryKey: ["retrieval", runId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/runs/{run_id}/retrieval", { params: { path: { run_id: runId } } })),
  });
}

export function useUpdateRetrievalSettings(runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: RetrievalSettingsIn) =>
      unwrap(
        api.PATCH("/api/v1/runs/{run_id}/retrieval", {
          params: { path: { run_id: runId } },
          body,
        }),
      ),
    onSuccess: (data) => {
      qc.setQueryData(["retrieval", runId], data);
    },
  });
}
