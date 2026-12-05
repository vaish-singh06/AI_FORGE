import { useState } from "react";
import { useParams } from "react-router";

import { useRun } from "@/api/runs";
import { ArtifactViewer } from "@/components/ArtifactViewer";
import { EventLog } from "@/components/EventLog";
import { GatePanel } from "@/components/GatePanel";
import { RunActions } from "@/components/RunActions";
import { StageStepper } from "@/components/StageStepper";
import { useRunEvents } from "@/hooks/useRunEvents";
import { artifactLabel, formatUsd, gateFor } from "@/lib/stages";
import { usePageTitle } from "@/lib/usePageTitle";

export function RunPage() {
  const { runId = "" } = useParams();
  usePageTitle("Run");
  const run = useRun(runId);
  const live = useRunEvents(runId);
  const [openKind, setOpenKind] = useState<string | null>(null);

  if (run.isPending) return <p role="status">Loading run…</p>;
  if (run.isError) return <p role="alert">Run not found.</p>;
  const r = run.data;
  const gate = gateFor(r.state);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Run</h1>
        <p className="mt-1">
          State: <strong data-testid="run-state">{r.state}</strong>
          {r.paused_reason && <> (paused: {r.paused_reason})</>}
        </p>
        {r.failed_reason && (
          <p role="alert" className="mt-1 text-red-700">
            {r.failed_reason}
          </p>
        )}
        <p className="mt-1 text-sm">
          Model:{" "}
          <span data-testid="run-model">
            {r.model ? `${r.model} (${r.provider})` : "test stubs"}
          </span>
        </p>
        <p className="mt-1 text-sm" aria-label="Cost">
          Cost: <span data-testid="run-cost">{formatUsd(r.cost_usd)}</span> of{" "}
          {formatUsd(r.cost_cap_usd)}
        </p>
      </div>
      <StageStepper state={r.state} resumeState={r.resume_state} />
      {gate && <GatePanel runId={r.id} gate={gate} />}
      <RunActions run={r} />
      <section aria-labelledby="artifacts-heading">
        <h2 id="artifacts-heading" className="text-lg font-semibold">
          Artifacts
        </h2>
        {r.artifacts.length === 0 && <p className="text-neutral-600">None yet.</p>}
        <ul className="mt-2 flex flex-wrap gap-2">
          {r.artifacts.map((a) => (
            <li key={a.kind}>
              <button
                type="button"
                onClick={() => {
                  setOpenKind(openKind === a.kind ? null : a.kind);
                }}
                aria-expanded={openKind === a.kind}
                className="rounded border border-neutral-400 px-2 py-1 text-sm underline"
              >
                {artifactLabel(a.kind)} v{a.version}
              </button>
            </li>
          ))}
        </ul>
        {openKind && <ArtifactViewer runId={r.id} kind={openKind} />}
      </section>
      <EventLog events={live.events} mode={live.mode} />
    </div>
  );
}
