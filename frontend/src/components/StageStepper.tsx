import { STAGES, type StageStatus, stageStatuses } from "@/lib/stages";

const STYLE = new Map<StageStatus, string>([
  ["done", "border-green-700 bg-green-50 text-green-900"],
  ["current", "border-blue-700 bg-blue-50 text-blue-900 font-semibold"],
  ["todo", "border-neutral-300 text-neutral-600"],
]);
const LABEL = new Map<StageStatus, string>([
  ["done", "done"],
  ["current", "current"],
  ["todo", "not started"],
]);

export function StageStepper({
  state,
  resumeState,
}: {
  state: string;
  resumeState?: string | null;
}) {
  const statuses = stageStatuses(state, resumeState);
  return (
    <ol aria-label="Pipeline stages" className="flex flex-wrap gap-2">
      {STAGES.map((stage, i) => {
        const status = statuses.at(i) ?? "todo";
        return (
          <li
            key={stage.state}
            aria-current={status === "current" ? "step" : undefined}
            className={`rounded border px-2 py-1 text-sm ${STYLE.get(status) ?? ""}`}
          >
            {stage.label}
            <span className="sr-only"> ({LABEL.get(status)})</span>
          </li>
        );
      })}
    </ol>
  );
}
