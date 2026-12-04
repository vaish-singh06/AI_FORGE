import { type Run, type RunAction, useRunAction } from "@/api/runs";
import { isCancellable } from "@/lib/stages";

export function RunActions({ run }: { run: Run }) {
  const action = useRunAction(run.id);
  const buttons: { key: RunAction; label: string; show: boolean }[] = [
    { key: "resume", label: "Resume", show: run.state === "Paused" },
    { key: "retry", label: "Retry", show: run.state === "Failed" },
    { key: "cancel", label: "Cancel run", show: isCancellable(run.state) },
  ];
  return (
    <div className="flex flex-wrap items-center gap-2">
      {buttons
        .filter((b) => b.show)
        .map((b) => (
          <button
            key={b.key}
            type="button"
            disabled={action.isPending}
            onClick={() => {
              action.mutate(b.key);
            }}
            className="rounded border border-neutral-500 px-3 py-1.5 disabled:opacity-50"
          >
            {b.label}
          </button>
        ))}
      {action.isError && (
        <p role="alert" className="text-red-700">
          {action.error.message}
        </p>
      )}
    </div>
  );
}
