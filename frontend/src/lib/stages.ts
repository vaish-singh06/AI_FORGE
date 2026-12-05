/** Pipeline stages in order (mirrors backend forge/pipeline/states.py STAGE_ORDER). */
export const STAGES = [
  { state: "Clarifying", label: "Clarify" },
  { state: "AwaitingAnswers", label: "Your answers", input: true },
  { state: "Briefing", label: "Brief" },
  { state: "AwaitingBrief", label: "Confirm brief", input: true },
  { state: "Researching", label: "Research" },
  { state: "Synthesising", label: "Synthesise" },
  { state: "AwaitingGateA", label: "Gate A", gate: "A" },
  { state: "Designing", label: "Design" },
  { state: "AwaitingGateB", label: "Gate B", gate: "B" },
  { state: "Documenting", label: "Documents" },
  { state: "Planning", label: "Plan" },
  { state: "Provisioning", label: "Services" },
  { state: "AwaitingGateC", label: "Gate C", gate: "C" },
  { state: "Exporting", label: "Export" },
  { state: "Delivered", label: "Delivered" },
] as const;

export type StageStatus = "done" | "current" | "todo";

/** States in which the run can be cancelled (everything except finished ones). */
export const isCancellable = (state: string) => !["Delivered", "Cancelled"].includes(state);

/** Position in the pipeline; Paused/Failed runs use the state they will resume at. */
export function stageIndex(state: string, resumeState?: string | null): number {
  const effective = (state === "Paused" || state === "Failed") && resumeState ? resumeState : state;
  return STAGES.findIndex((s) => s.state === effective);
}

export function stageStatuses(state: string, resumeState?: string | null): StageStatus[] {
  const current = state === "Delivered" ? STAGES.length : stageIndex(state, resumeState);
  return STAGES.map((_, i) => (i < current ? "done" : i === current ? "current" : "todo"));
}

export function gateFor(state: string): "A" | "B" | "C" | null {
  const stage = STAGES.find((s) => s.state === state);
  return stage && "gate" in stage ? stage.gate : null;
}

/** True while the run waits for the user's own input (answers or brief confirmation). */
export function waitsForUser(state: string): boolean {
  const stage = STAGES.find((s) => s.state === state);
  return stage !== undefined && "input" in stage;
}

const ARTIFACT_LABELS = new Map<string, string>([
  ["intake_brief", "Intake brief"],
  ["clarification_set", "Clarifying questions"],
  ["idea_brief", "Idea brief"],
  ["research_findings", "Research findings"],
  ["research_dossier", "Research dossier"],
  ["design_options", "Design options"],
  ["document_suite", "Document suite"],
  ["implementation_plan", "Implementation plan"],
  ["service_runbook", "Service runbook"],
  ["export_manifest", "Export manifest"],
]);

/** Human label for an artifact kind (kinds come from the server, so no object indexing). */
export function artifactLabel(kind: string): string {
  return ARTIFACT_LABELS.get(kind) ?? kind;
}

export function formatUsd(value: string): string {
  const n = Number(value);
  return Number.isFinite(n) ? `US$${n.toFixed(4)}` : value;
}
