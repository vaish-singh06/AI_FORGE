/** M2: idea inputs, clarifying questions and the idea brief. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { type RunChoice, unwrap } from "@/api/runs";
import { api } from "@/lib/http";

export type Inputs = components["schemas"]["InputsOut"];
export type InputItem = components["schemas"]["InputOut"];
export type Clarification = components["schemas"]["ClarificationOut"];
export type Question = components["schemas"]["Question"];
export type AnswerIn = components["schemas"]["AnswerIn"];
export type BriefOut = components["schemas"]["BriefOut"];
export type IdeaBrief = components["schemas"]["IdeaBrief"];
export type Size = "S" | "M" | "L";

const path = (runId: string) => ({ params: { path: { run_id: runId } } });

// ---- inputs (Draft runs) -------------------------------------------------------------------
export function useInputs(runId: string, enabled = true) {
  return useQuery({
    queryKey: ["inputs", runId],
    enabled,
    queryFn: () => unwrap(api.GET("/api/v1/runs/{run_id}/inputs", path(runId))),
  });
}

export async function addLink(runId: string, url: string): Promise<Inputs> {
  return unwrap(api.POST("/api/v1/runs/{run_id}/inputs/links", { ...path(runId), body: { url } }));
}

export async function addFile(runId: string, file: File): Promise<Inputs> {
  const form = new FormData();
  form.append("file", file, file.name);
  return unwrap(
    api.POST("/api/v1/runs/{run_id}/inputs/files", {
      ...path(runId),
      body: form as unknown as { file: string },
      bodySerializer: (b) => b as unknown as FormData,
    }),
  );
}

export function useInputMutations(runId: string) {
  const qc = useQueryClient();
  const set = (data: Inputs) => qc.setQueryData(["inputs", runId], data);
  return {
    addLink: useMutation({ mutationFn: (url: string) => addLink(runId, url), onSuccess: set }),
    addFile: useMutation({ mutationFn: (f: File) => addFile(runId, f), onSuccess: set }),
    remove: useMutation({
      mutationFn: (inputId: string) =>
        unwrap(
          api.DELETE("/api/v1/runs/{run_id}/inputs/{input_id}", {
            params: { path: { run_id: runId, input_id: inputId } },
          }),
        ),
      onSuccess: set,
    }),
    begin: useMutation({
      mutationFn: () => unwrap(api.POST("/api/v1/runs/{run_id}/start", path(runId))),
      onSuccess: (run) => qc.setQueryData(["run", runId], run),
    }),
  };
}

/** Create the project and a Draft run (its idea text becomes the first input). */
export async function createDraft(body: {
  title: string;
  idea_text: string;
  run?: RunChoice;
}): Promise<components["schemas"]["RunOut"]> {
  const { run, ...project } = body;
  const p = await unwrap(api.POST("/api/v1/projects", { body: project }));
  return unwrap(
    api.POST("/api/v1/projects/{project_id}/runs", {
      params: { path: { project_id: p.id } },
      body: { ...run, start: false },
    }),
  );
}

// ---- questions ------------------------------------------------------------------------------
export function useClarification(runId: string, enabled = true) {
  return useQuery({
    queryKey: ["clarification", runId],
    enabled,
    queryFn: () => unwrap(api.GET("/api/v1/runs/{run_id}/clarification", path(runId))),
  });
}

export function useClarifyMutations(runId: string) {
  const qc = useQueryClient();
  const setRun = (run: components["schemas"]["RunOut"]) => {
    qc.setQueryData(["run", runId], run);
    void qc.invalidateQueries({ queryKey: ["clarification", runId] });
  };
  return {
    save: useMutation({
      mutationFn: (answers: AnswerIn[]) =>
        unwrap(api.PUT("/api/v1/runs/{run_id}/answers", { ...path(runId), body: { answers } })),
      onSuccess: (data) => qc.setQueryData(["clarification", runId], data),
    }),
    submit: useMutation({
      mutationFn: (v: { answers: AnswerIn[]; skip_rest: boolean; confirm: boolean }) =>
        unwrap(api.POST("/api/v1/runs/{run_id}/answers/submit", { ...path(runId), body: v })),
      onSuccess: setRun,
    }),
    size: useMutation({
      mutationFn: (size: Size) =>
        unwrap(api.POST("/api/v1/runs/{run_id}/size", { ...path(runId), body: { size } })),
      onSuccess: setRun,
    }),
  };
}

// ---- brief ----------------------------------------------------------------------------------
export function useBrief(runId: string, enabled = true) {
  return useQuery({
    queryKey: ["brief", runId],
    enabled,
    queryFn: () => unwrap(api.GET("/api/v1/runs/{run_id}/brief", path(runId))),
  });
}

export function useBriefMutations(runId: string) {
  const qc = useQueryClient();
  return {
    edit: useMutation({
      mutationFn: (brief: IdeaBrief) =>
        unwrap(
          api.PUT("/api/v1/runs/{run_id}/brief", {
            ...path(runId),
            body: { brief: brief },
          }),
        ),
      onSuccess: (data) => qc.setQueryData(["brief", runId], data),
    }),
    confirm: useMutation({
      mutationFn: () => unwrap(api.POST("/api/v1/runs/{run_id}/brief/confirm", path(runId))),
      onSuccess: (run) => qc.setQueryData(["run", runId], run),
    }),
  };
}

/** Load one stored brief version (version history). */
export function useBriefVersion(runId: string, version: number | null) {
  return useQuery({
    queryKey: ["artifact", runId, "idea_brief", version],
    enabled: version !== null,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/runs/{run_id}/artifacts/{kind}", {
          params: {
            path: { run_id: runId, kind: "idea_brief" },
            query: { version: version ?? undefined },
          },
        }),
      ),
  });
}
