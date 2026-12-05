import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useParams } from "react-router";

import {
  type AnswerIn,
  type Question,
  type Size,
  useClarification,
  useClarifyMutations,
} from "@/api/intake";
import { useRun } from "@/api/runs";
import { usePageTitle } from "@/lib/usePageTitle";

const AUTOSAVE_MS = 800;
const ANSWER_MAX = 2000;
const SIZES: [Size, string][] = [
  ["S", "Small: one simple app, one kind of user (3–5 questions)"],
  ["M", "Medium: several features or roles, or one integration (8–15 questions)"],
  ["L", "Large: many roles, integrations, payments or real-time needs (8–15 questions)"],
];

type Draft = Record<string, AnswerIn>;

function QuestionCard({
  q,
  answer,
  onChange,
}: {
  q: Question;
  answer: AnswerIn | undefined;
  onChange: (a: AnswerIn) => void;
}) {
  const textId = `${q.id}-text`;
  const isText = answer?.source === "text";
  return (
    <li className="rounded border border-neutral-300 p-4">
      <fieldset>
        <legend className="font-medium">
          <span className="text-neutral-600">{q.id}.</span> {q.text}
        </legend>
        <p className="mt-1 text-sm text-neutral-700">Affects: {q.decision}</p>
        <div
          className="mt-3 flex flex-wrap gap-2"
          role="group"
          aria-label={`Suggestions for ${q.id}`}
        >
          {q.suggestions.map((s) => {
            const chosen = answer?.source === "choice" && answer.value === s;
            return (
              <button
                key={s}
                type="button"
                aria-pressed={chosen}
                onClick={() => {
                  onChange({ question_id: q.id, source: "choice", value: s });
                }}
                className={`rounded-full border px-3 py-1 text-sm ${
                  chosen ? "border-blue-800 bg-blue-700 text-white" : "border-neutral-500"
                }`}
              >
                {s}
              </button>
            );
          })}
          <button
            type="button"
            aria-pressed={answer?.source === "default"}
            onClick={() => {
              onChange({ question_id: q.id, source: "default" });
            }}
            className={`rounded-full border px-3 py-1 text-sm ${
              answer?.source === "default"
                ? "border-neutral-800 bg-neutral-800 text-white"
                : "border-dashed border-neutral-500"
            }`}
          >
            Use default ({q.default})
          </button>
        </div>
        {q.allow_free_text && (
          <div className="mt-3">
            <label htmlFor={textId} className="block text-sm">
              Or write your own answer
            </label>
            <textarea
              id={textId}
              rows={2}
              maxLength={ANSWER_MAX}
              value={isText ? (answer.value ?? "") : ""}
              onChange={(e) => {
                onChange({ question_id: q.id, source: "text", value: e.target.value });
              }}
              className="mt-1 w-full rounded border border-neutral-400 p-2"
            />
          </div>
        )}
      </fieldset>
    </li>
  );
}

/** Only complete answers are sent: free text must not be blank. */
function sendable(draft: Draft): AnswerIn[] {
  return Object.values(draft).filter((a) => a.source !== "text" || (a.value ?? "").trim());
}

export function ClarifyPage() {
  const { runId = "" } = useParams();
  usePageTitle("Clarifying questions");
  const run = useRun(runId);
  const waiting = run.data?.state === "AwaitingAnswers";
  const cs = useClarification(runId, waiting);
  const m = useClarifyMutations(runId);
  const [draft, setDraft] = useState<Draft>({});
  const [loadedVersion, setLoadedVersion] = useState<number | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [dirty, setDirty] = useState(false);

  // Start from the saved answers whenever a new question set arrives (state derived during
  // render, as React recommends, instead of in an effect).
  if (cs.data && cs.data.version !== loadedVersion) {
    if (loadedVersion === null || !dirty) {
      const saved: Draft = {};
      for (const a of cs.data.answers) {
        saved[a.question_id] = { question_id: a.question_id, source: a.source, value: a.value };
      }
      setDraft(saved);
    }
    setLoadedVersion(cs.data.version);
  }

  // Autosave a moment after the last change.
  useEffect(() => {
    if (!dirty) return;
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      const answers = sendable(draft);
      if (answers.length) m.save.mutate(answers);
      setDirty(false);
    }, AUTOSAVE_MS);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [draft, dirty, m.save]);

  if (m.submit.isSuccess || m.size.isSuccess) return <Navigate to={`/runs/${runId}`} />;
  if (run.isPending) return <p role="status">Loading…</p>;
  if (run.isError) return <p role="alert">Run not found.</p>;
  if (run.data.state === "AwaitingBrief") return <Navigate to={`/runs/${runId}/brief`} replace />;
  if (!waiting) {
    return (
      <>
        <h1 className="text-2xl font-semibold">Clarifying questions</h1>
        <p className="mt-2">
          This run is not waiting for answers (state: {run.data.state}).{" "}
          <Link to={`/runs/${runId}`} className="underline">
            Back to the run
          </Link>
        </p>
      </>
    );
  }
  if (cs.isPending) return <p role="status">Loading questions…</p>;
  if (cs.isError) return <p role="alert">{cs.error.message}</p>;

  const data = cs.data;
  const answered = data.questions.filter((q) => {
    const a = draft[q.id];
    return a && (a.source !== "text" || (a.value ?? "").trim());
  }).length;
  const busy = m.submit.isPending || m.size.isPending;
  const change = (a: AnswerIn) => {
    setDraft((d) => ({ ...d, [a.question_id]: a }));
    setDirty(true);
  };
  const submit = (skipRest: boolean, confirm = false) => {
    if (timer.current) clearTimeout(timer.current);
    setDirty(false);
    m.submit.mutate({ answers: sendable(draft), skip_rest: skipRest, confirm });
  };
  const skipAll = answered === 0;

  return (
    <>
      <h1 className="text-2xl font-semibold">Clarifying questions</h1>
      <p className="mt-1 text-neutral-700">
        Each answer changes a design or document decision. Skip any you are unsure of: FORGE uses
        the default and marks it in the brief.
      </p>

      <section
        aria-labelledby="size-heading"
        className="mt-4 rounded border border-neutral-300 p-3"
      >
        <h2 id="size-heading" className="sr-only">
          Idea size
        </h2>
        <p>
          Size:{" "}
          <strong data-testid="size-badge" className="rounded bg-neutral-200 px-2 py-0.5">
            {data.size}
          </strong>{" "}
          <span className="text-sm text-neutral-700">{data.size_reason}</span>
        </p>
        <label htmlFor="size" className="mt-2 block text-sm">
          Not right? Change the size (new questions will be asked)
        </label>
        <select
          id="size"
          value={data.size}
          disabled={busy}
          onChange={(e) => {
            m.size.mutate(e.target.value as Size);
          }}
          className="mt-1 rounded border border-neutral-400 p-1"
        >
          {SIZES.map(([s, help]) => (
            <option key={s} value={s}>
              {help}
            </option>
          ))}
        </select>
      </section>

      <p className="mt-4" role="status" aria-live="polite" data-testid="progress">
        {answered} of {data.total} answered
        {m.save.isPending && " · saving…"}
        {m.save.isSuccess && !dirty && " · saved"}
      </p>
      {m.save.isError && (
        <p role="alert" className="text-red-700">
          Could not save: {m.save.error.message}
        </p>
      )}

      <ol className="mt-4 space-y-4">
        {data.questions.map((q) => (
          <QuestionCard key={q.id} q={q} answer={draft[q.id]} onChange={change} />
        ))}
      </ol>

      {(m.submit.isError || m.size.isError) && (
        <p role="alert" className="mt-4 text-red-700">
          {(m.submit.error ?? m.size.error)?.message}
        </p>
      )}
      <div className="mt-6 flex flex-wrap gap-3">
        <button
          type="button"
          disabled={busy || answered < data.total}
          onClick={() => {
            submit(false);
          }}
          className="rounded bg-blue-700 px-3 py-2 text-white disabled:opacity-50"
        >
          Submit answers
        </button>
        <button
          type="button"
          disabled={busy}
          aria-describedby="skip-help"
          onClick={() => {
            submit(true, skipAll);
          }}
          className="rounded border border-neutral-600 px-3 py-2"
        >
          {skipAll ? "Skip all, use defaults" : "Skip the rest, use defaults"}
        </button>
      </div>
      <p id="skip-help" className="mt-2 text-sm text-neutral-700">
        {skipAll
          ? "Skipping all confirms the brief built from the defaults and starts research in one step. You can still open and edit the brief later."
          : "You will review the brief before research starts."}
      </p>
    </>
  );
}
