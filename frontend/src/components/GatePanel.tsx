import { useId, useState } from "react";

import { type Gate, useGateDecision } from "@/api/runs";

export function GatePanel({ runId, gate }: { runId: string; gate: Gate }) {
  const [comment, setComment] = useState("");
  const decide = useGateDecision(runId);
  const commentId = useId();
  const submit = (decision: "approve" | "reject") => {
    decide.mutate({ gate, decision, comment });
  };
  return (
    <section
      aria-labelledby="gate-heading"
      className="rounded border border-amber-400 bg-amber-50 p-4"
    >
      <h2 id="gate-heading" className="text-lg font-semibold">
        Gate {gate}: your decision is needed
      </h2>
      <p className="mt-1 text-sm">Review the latest artifact, then approve or send it back.</p>
      <label htmlFor={commentId} className="mt-3 block text-sm font-medium">
        Comment (optional)
      </label>
      <textarea
        id={commentId}
        value={comment}
        maxLength={2000}
        onChange={(e) => {
          setComment(e.target.value);
        }}
        className="mt-1 w-full rounded border border-neutral-400 p-2"
        rows={2}
      />
      <div className="mt-3 flex gap-2">
        <button
          type="button"
          disabled={decide.isPending}
          onClick={() => {
            submit("approve");
          }}
          className="rounded bg-green-700 px-3 py-1.5 text-white disabled:opacity-50"
        >
          Approve Gate {gate}
        </button>
        <button
          type="button"
          disabled={decide.isPending}
          onClick={() => {
            submit("reject");
          }}
          className="rounded border border-neutral-500 px-3 py-1.5 disabled:opacity-50"
        >
          Reject
        </button>
      </div>
      {decide.isError && (
        <p role="alert" className="mt-2 text-red-700">
          {decide.error.message}
        </p>
      )}
    </section>
  );
}
