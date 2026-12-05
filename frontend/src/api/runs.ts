import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { api, toApiError } from "@/lib/http";

export type Project = components["schemas"]["ProjectOut"];
export type Run = components["schemas"]["RunOut"];
export type RunEvent = components["schemas"]["EventOut"];
export type Artifact = components["schemas"]["ArtifactOut"];
export type Gate = "A" | "B" | "C";
/** Model choice for a new run; `start` is set by the caller (the API defaults it to true). */
export type RunChoice = Omit<components["schemas"]["RunCreate"], "start">;

async function unwrap<T>(
  p: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await p;
  if (data !== undefined) return data;
  throw toApiError(response.status, error);
}

export function useProjects() {
  return useQuery({
    queryKey: ["projects"],
    queryFn: () => unwrap(api.GET("/api/v1/projects")),
  });
}

export function useRun(runId: string) {
  return useQuery({
    queryKey: ["run", runId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/runs/{run_id}", { params: { path: { run_id: runId } } })),
  });
}

export function useArtifact(runId: string, kind: string | null) {
  return useQuery({
    queryKey: ["artifact", runId, kind],
    enabled: kind !== null,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/runs/{run_id}/artifacts/{kind}", {
          params: { path: { run_id: runId, kind: kind ?? "" } },
        }),
      ),
  });
}

export async function fetchEventsAfter(runId: string, after: number): Promise<RunEvent[]> {
  return unwrap(
    api.GET("/api/v1/runs/{run_id}/events", {
      params: { path: { run_id: runId }, query: { after } },
    }),
  );
}

export function useStartIdea() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ run, ...body }: { title: string; idea_text: string; run?: RunChoice }) => {
      const project = await unwrap(api.POST("/api/v1/projects", { body }));
      return unwrap(
        api.POST("/api/v1/projects/{project_id}/runs", {
          params: { path: { project_id: project.id } },
          body: { ...run, start: true },
        }),
      );
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["projects"] }),
  });
}

export type RunAction = "cancel" | "pause" | "resume" | "retry";

export function useRunAction(runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (action: RunAction) => {
      const params = { params: { path: { run_id: runId } } };
      switch (action) {
        case "cancel":
          return unwrap(api.POST("/api/v1/runs/{run_id}/cancel", params));
        case "pause":
          return unwrap(api.POST("/api/v1/runs/{run_id}/pause", params));
        case "resume":
          return unwrap(api.POST("/api/v1/runs/{run_id}/resume", params));
        case "retry":
          return unwrap(api.POST("/api/v1/runs/{run_id}/retry", params));
      }
    },
    onSuccess: (run) => qc.setQueryData(["run", runId], run),
  });
}

export function useGateDecision(runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { gate: Gate; decision: "approve" | "reject"; comment: string }) =>
      unwrap(
        api.POST("/api/v1/runs/{run_id}/gates/{gate}", {
          params: { path: { run_id: runId, gate: v.gate } },
          body: { decision: v.decision, comment: v.comment },
        }),
      ),
    onSuccess: (run) => qc.setQueryData(["run", runId], run),
  });
}
