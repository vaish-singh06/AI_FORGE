import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { unwrap } from "@/api/runs";
import type { components } from "@/api/schema";
import { api } from "@/lib/http";

export type Claim = components["schemas"]["ClaimOut"];
export type ClaimSourceView = components["schemas"]["ClaimSourceOut"];
export type ClaimPage = components["schemas"]["ClaimPage"];
export type ContradictionView = components["schemas"]["ContradictionOut"];
export type MissionView = components["schemas"]["MissionOut"];
export type ResearchSettings = components["schemas"]["ResearchSettingsOut"];

export interface ClaimFilters {
  mission: string;
  status: string;
  tier: string;
  kind: string;
}

export const NO_FILTERS: ClaimFilters = { mission: "", status: "", tier: "", kind: "" };
export const PAGE = 100;

export function useClaims(runId: string, f: ClaimFilters, offset: number) {
  return useQuery({
    queryKey: ["claims", runId, f, offset],
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/runs/{run_id}/claims", {
          params: {
            path: { run_id: runId },
            query: {
              mission: (f.mission || undefined) as "A" | undefined,
              status: (f.status || undefined) as "verified" | undefined,
              tier: (f.tier || undefined) as "T1" | undefined,
              kind: (f.kind || undefined) as "fact" | undefined,
              offset,
              limit: PAGE,
            },
          },
        }),
      ),
  });
}

export function useContradictions(runId: string) {
  return useQuery({
    queryKey: ["contradictions", runId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/runs/{run_id}/contradictions", { params: { path: { run_id: runId } } }),
      ),
  });
}

export function useMissions(runId: string) {
  return useQuery({
    queryKey: ["missions", runId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/runs/{run_id}/missions", { params: { path: { run_id: runId } } })),
  });
}

export function useResearchSettings(runId: string) {
  return useQuery({
    queryKey: ["research-settings", runId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/runs/{run_id}/research", { params: { path: { run_id: runId } } })),
  });
}

export function useUpdateResearchSettings(runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (shares: Record<string, number>) =>
      unwrap(
        api.PATCH("/api/v1/runs/{run_id}/research", {
          params: { path: { run_id: runId } },
          body: { budget_shares: shares },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["research-settings", runId] }),
  });
}
