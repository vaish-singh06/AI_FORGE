import { useState } from "react";
import { Link, Navigate, useParams } from "react-router";

import type { components } from "@/api/schema";
import { type IdeaBrief, useBrief, useBriefMutations, useBriefVersion } from "@/api/intake";
import { useRun } from "@/api/runs";
import { usePageTitle } from "@/lib/usePageTitle";

type Provenance = components["schemas"]["Provenance"];
type Feature = components["schemas"]["Feature"];
type ListField =
  | "target_users"
  | "jobs_to_be_done"
  | "non_goals"
  | "success_metrics"
  | "assumptions"
  | "open_questions";

/** Brief editing is possible once a brief exists, until the run is cancelled. */
const NOT_YET = new Set(["Draft", "Clarifying", "AwaitingAnswers", "Briefing"]);
const PRIORITIES = ["must", "should", "could", "wont"] as const;

/** "default" / "assumed" marks for a field path (exact path or any child of it). */
export function marksFor(provenance: Provenance[] | undefined, field: string): string[] {
  const kinds = new Set<string>();
  for (const p of provenance ?? []) {
    if (p.field === field || p.field.startsWith(`${field}.`) || p.field.startsWith(`${field}[`)) {
      if (p.kind === "default" || p.kind === "assumed") kinds.add(p.kind);
    }
  }
  return [...kinds].sort();
}

/** After removing item `index` of a list, drop its provenance and shift later indexes down. */
export function dropFromProvenance(
  provenance: Provenance[] | undefined,
  list: string,
  index: number,
): Provenance[] {
  const prefix = `${list}[`;
  const out: Provenance[] = [];
  for (const p of provenance ?? []) {
    const close = p.field.indexOf("]");
    const i = p.field.startsWith(prefix) ? Number(p.field.slice(prefix.length, close)) : NaN;
    if (Number.isNaN(i)) {
      out.push(p);
    } else if (i !== index) {
      const rest = p.field.slice(close + 1);
      out.push(i > index ? { ...p, field: `${prefix}${String(i - 1)}]${rest}` } : p);
    }
  }
  return out;
}

function getList(brief: IdeaBrief, field: ListField): string[] {
  switch (field) {
    case "target_users":
      return brief.target_users ?? [];
    case "jobs_to_be_done":
      return brief.jobs_to_be_done ?? [];
    case "non_goals":
      return brief.non_goals ?? [];
    case "success_metrics":
      return brief.success_metrics ?? [];
    case "assumptions":
      return brief.assumptions ?? [];
    case "open_questions":
      return brief.open_questions ?? [];
  }
}

function Marks({ kinds }: { kinds: string[] }) {
  if (kinds.length === 0) return null;
  return (
    <>
      {kinds.map((k) => (
        <span
          key={k}
          className={`ml-2 rounded px-1.5 py-0.5 text-xs ${
            k === "assumed" ? "bg-amber-100 text-amber-900" : "bg-sky-100 text-sky-900"
          }`}
        >
          {k === "assumed" ? "assumed" : "default answer"}
        </span>
      ))}
    </>
  );
}

function ListEditor({
  label,
  field,
  brief,
  readOnly,
  onChange,
}: {
  label: string;
  field: ListField;
  brief: IdeaBrief;
  readOnly: boolean;
  onChange: (b: IdeaBrief) => void;
}) {
  const items = getList(brief, field);
  const [draft, setDraft] = useState("");
  const addId = `${field}-new`;
  return (
    <fieldset className="rounded border border-neutral-300 p-3">
      <legend className="px-1 font-medium">{label}</legend>
      {items.length === 0 && <p className="text-sm text-neutral-600">None.</p>}
      <ul className="space-y-2">
        {items.map((item, i) => (
          <li key={`${field}-${String(i)}`} className="flex items-center gap-2">
            <label htmlFor={`${field}-${String(i)}`} className="sr-only">
              {label} {i + 1}
            </label>
            <input
              id={`${field}-${String(i)}`}
              value={item}
              readOnly={readOnly}
              maxLength={300}
              onChange={(e) => {
                const value = e.target.value;
                onChange({ ...brief, [field]: items.map((x, j) => (j === i ? value : x)) });
              }}
              className="w-full rounded border border-neutral-400 p-1"
            />
            <Marks kinds={marksFor(brief.provenance, `${field}[${String(i)}]`)} />
            {!readOnly && (
              <button
                type="button"
                aria-label={`Remove ${label.toLowerCase()} ${String(i + 1)}`}
                onClick={() => {
                  onChange({
                    ...brief,
                    [field]: items.filter((_, j) => j !== i),
                    provenance: dropFromProvenance(brief.provenance, field, i),
                  });
                }}
                className="text-sm underline"
              >
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
      {!readOnly && (
        <div className="mt-2 flex gap-2">
          <label htmlFor={addId} className="sr-only">
            New {label.toLowerCase()}
          </label>
          <input
            id={addId}
            value={draft}
            maxLength={300}
            placeholder={`Add to ${label.toLowerCase()}`}
            onChange={(e) => {
              setDraft(e.target.value);
            }}
            className="w-full rounded border border-neutral-400 p-1"
          />
          <button
            type="button"
            disabled={!draft.trim()}
            onClick={() => {
              onChange({ ...brief, [field]: [...items, draft.trim()] });
              setDraft("");
            }}
            className="rounded border border-neutral-600 px-2 text-sm disabled:opacity-50"
          >
            Add
          </button>
        </div>
      )}
    </fieldset>
  );
}

function FeaturesEditor({
  brief,
  readOnly,
  onChange,
}: {
  brief: IdeaBrief;
  readOnly: boolean;
  onChange: (b: IdeaBrief) => void;
}) {
  const features = brief.core_features ?? [];
  const set = (next: Feature[], provenance = brief.provenance) => {
    onChange({ ...brief, core_features: next, provenance });
  };
  return (
    <fieldset className="rounded border border-neutral-300 p-3">
      <legend className="px-1 font-medium">Core features</legend>
      <ul className="space-y-2">
        {features.map((f, i) => (
          <li key={`feature-${String(i)}`} className="flex flex-wrap items-center gap-2">
            <label htmlFor={`feature-${String(i)}`} className="sr-only">
              Feature {i + 1}
            </label>
            <input
              id={`feature-${String(i)}`}
              value={f.name}
              readOnly={readOnly}
              maxLength={300}
              onChange={(e) => {
                set(features.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)));
              }}
              className="min-w-0 flex-1 rounded border border-neutral-400 p-1"
            />
            <label htmlFor={`priority-${String(i)}`} className="sr-only">
              Priority of feature {i + 1}
            </label>
            <select
              id={`priority-${String(i)}`}
              value={f.priority}
              disabled={readOnly}
              onChange={(e) => {
                const priority = e.target.value as Feature["priority"];
                set(features.map((x, j) => (j === i ? { ...x, priority } : x)));
              }}
              className="rounded border border-neutral-400 p-1"
            >
              {PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
            <Marks kinds={marksFor(brief.provenance, `core_features[${String(i)}]`)} />
            {!readOnly && features.length > 1 && (
              <button
                type="button"
                aria-label={`Remove feature ${String(i + 1)}`}
                onClick={() => {
                  set(
                    features.filter((_, j) => j !== i),
                    dropFromProvenance(brief.provenance, "core_features", i),
                  );
                }}
                className="text-sm underline"
              >
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
      {!readOnly && (
        <button
          type="button"
          onClick={() => {
            set([...features, { name: "New feature", description: "", priority: "should" }]);
          }}
          className="mt-2 rounded border border-neutral-600 px-2 text-sm"
        >
          Add feature
        </button>
      )}
    </fieldset>
  );
}

function TextField({
  id,
  label,
  value,
  multiline,
  readOnly,
  marks,
  max,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  multiline?: boolean;
  readOnly: boolean;
  marks: string[];
  max: number;
  onChange: (v: string) => void;
}) {
  const common = {
    id,
    value,
    readOnly,
    maxLength: max,
    className: "mt-1 w-full rounded border border-neutral-400 p-2",
  };
  return (
    <div>
      <label htmlFor={id} className="block font-medium">
        {label}
        <Marks kinds={marks} />
      </label>
      {multiline ? (
        <textarea
          {...common}
          rows={4}
          onChange={(e) => {
            onChange(e.target.value);
          }}
        />
      ) : (
        <input
          {...common}
          onChange={(e) => {
            onChange(e.target.value);
          }}
        />
      )}
    </div>
  );
}

export function BriefPage() {
  const { runId = "" } = useParams();
  usePageTitle("Idea brief");
  const run = useRun(runId);
  const state = run.data?.state ?? "";
  const ready = run.data !== undefined && !NOT_YET.has(state);
  const brief = useBrief(runId, ready);
  const m = useBriefMutations(runId);
  const [form, setForm] = useState<IdeaBrief | null>(null);
  const [baseVersion, setBaseVersion] = useState<number | null>(null);
  const [viewing, setViewing] = useState<number | null>(null);
  const old = useBriefVersion(runId, viewing);

  // A new saved version replaces the form (derived during render, not in an effect).
  if (brief.data && brief.data.version !== baseVersion) {
    setForm(brief.data.brief);
    setBaseVersion(brief.data.version);
  }

  if (m.confirm.isSuccess) return <Navigate to={`/runs/${runId}`} />;
  if (run.isPending) return <p role="status">Loading…</p>;
  if (run.isError) return <p role="alert">Run not found.</p>;
  if (state === "AwaitingAnswers") return <Navigate to={`/runs/${runId}/clarify`} replace />;
  if (!ready) {
    return (
      <>
        <h1 className="text-2xl font-semibold">Idea brief</h1>
        <p className="mt-2">
          The brief is not ready yet (state: {state}).{" "}
          <Link to={`/runs/${runId}`} className="underline">
            Back to the run
          </Link>
        </p>
      </>
    );
  }
  if (brief.isPending || !form) return <p role="status">Loading brief…</p>;
  if (brief.isError) return <p role="alert">{brief.error.message}</p>;

  const readOnly = viewing !== null || state === "Cancelled";
  const shown: IdeaBrief =
    viewing !== null && old.data ? (old.data.content as unknown as IdeaBrief) : form;
  const changed = JSON.stringify(form) !== JSON.stringify(brief.data.brief);
  const awaiting = state === "AwaitingBrief";
  const constraints = shown.constraints ?? {};
  const setConstraints = (patch: Partial<NonNullable<IdeaBrief["constraints"]>>) => {
    setForm({ ...form, constraints: { ...form.constraints, ...patch } });
  };
  const save = () => {
    m.edit.mutate(form);
  };
  const confirm = async () => {
    if (changed) await m.edit.mutateAsync(form);
    m.confirm.mutate();
  };

  return (
    <>
      <h1 className="text-2xl font-semibold">Idea brief</h1>
      <p className="mt-1 text-neutral-700">
        {awaiting
          ? "Check the brief. Edit anything that is wrong, then confirm it to start research."
          : "Confirmed. Edits are saved as a new version."}{" "}
        <span className="rounded bg-sky-100 px-1.5 text-xs text-sky-900">default answer</span> marks
        values from questions you skipped;{" "}
        <span className="rounded bg-amber-100 px-1.5 text-xs text-amber-900">assumed</span> marks
        values not in your material.
      </p>

      <nav aria-label="Versions" className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        <span>Versions:</span>
        {brief.data.versions.map((v) => {
          const latest = v.version === brief.data.version;
          const current = latest ? viewing === null : viewing === v.version;
          return (
            <button
              key={v.version}
              type="button"
              aria-current={current ? "true" : undefined}
              onClick={() => {
                setViewing(latest ? null : v.version);
              }}
              className={`rounded border px-2 py-0.5 ${current ? "border-blue-800 font-semibold" : ""}`}
            >
              v{v.version}
              {latest ? " (latest)" : ""}
            </button>
          );
        })}
      </nav>
      {viewing !== null && (
        <p role="status" className="mt-2 text-sm">
          Viewing v{viewing} (read only).{" "}
          <button
            type="button"
            className="underline"
            onClick={() => {
              setViewing(null);
            }}
          >
            Back to the latest
          </button>
        </p>
      )}

      <form
        className="mt-4 space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <TextField
          id="title"
          label="Title"
          value={shown.title}
          readOnly={readOnly}
          marks={marksFor(shown.provenance, "title")}
          max={200}
          onChange={(v) => {
            setForm({ ...form, title: v });
          }}
        />
        <TextField
          id="one-liner"
          label="One-line summary"
          value={shown.one_liner}
          readOnly={readOnly}
          marks={marksFor(shown.provenance, "one_liner")}
          max={300}
          onChange={(v) => {
            setForm({ ...form, one_liner: v });
          }}
        />
        <TextField
          id="problem"
          label="Problem"
          value={shown.problem}
          multiline
          readOnly={readOnly}
          marks={marksFor(shown.provenance, "problem")}
          max={4000}
          onChange={(v) => {
            setForm({ ...form, problem: v });
          }}
        />
        <ListEditor
          label="Target users"
          field="target_users"
          brief={shown}
          readOnly={readOnly}
          onChange={setForm}
        />
        <FeaturesEditor brief={shown} readOnly={readOnly} onChange={setForm} />
        <ListEditor
          label="Non-goals"
          field="non_goals"
          brief={shown}
          readOnly={readOnly}
          onChange={setForm}
        />
        <fieldset className="rounded border border-neutral-300 p-3">
          <legend className="px-1 font-medium">Constraints</legend>
          <div className="grid gap-3 sm:grid-cols-2">
            <TextField
              id="budget"
              label="Budget"
              value={constraints.budget ?? ""}
              readOnly={readOnly}
              marks={marksFor(shown.provenance, "constraints.budget")}
              max={300}
              onChange={(v) => {
                setConstraints({ budget: v || null });
              }}
            />
            <TextField
              id="deadline"
              label="Deadline"
              value={constraints.deadline ?? ""}
              readOnly={readOnly}
              marks={marksFor(shown.provenance, "constraints.deadline")}
              max={300}
              onChange={(v) => {
                setConstraints({ deadline: v || null });
              }}
            />
          </div>
          {(constraints.other ?? []).length > 0 && (
            <ul className="mt-3 space-y-1 text-sm">
              {(constraints.other ?? []).map((o, i) => (
                <li key={`other-${String(i)}`}>
                  {o}
                  <Marks kinds={marksFor(shown.provenance, `constraints.other[${String(i)}]`)} />
                </li>
              ))}
            </ul>
          )}
        </fieldset>
        <ListEditor
          label="Success metrics"
          field="success_metrics"
          brief={shown}
          readOnly={readOnly}
          onChange={setForm}
        />
        <ListEditor
          label="Assumptions"
          field="assumptions"
          brief={shown}
          readOnly={readOnly}
          onChange={setForm}
        />
        <ListEditor
          label="Open questions"
          field="open_questions"
          brief={shown}
          readOnly={readOnly}
          onChange={setForm}
        />
        <p className="text-sm">
          Size: <strong>{shown.size}</strong> — {shown.size_reason}
        </p>

        {(m.edit.isError || m.confirm.isError) && (
          <p role="alert" className="text-red-700">
            {(m.edit.error ?? m.confirm.error)?.message}
          </p>
        )}
        {m.edit.isSuccess && !changed && (
          <p role="status" className="text-sm">
            Saved as v{brief.data.version}.
          </p>
        )}
        {!readOnly && (
          <div className="flex flex-wrap gap-3">
            <button
              type="submit"
              disabled={!changed || m.edit.isPending}
              className="rounded border border-neutral-600 px-3 py-2 disabled:opacity-50"
            >
              Save changes
            </button>
            {awaiting && (
              <button
                type="button"
                disabled={m.edit.isPending || m.confirm.isPending}
                onClick={() => {
                  void confirm();
                }}
                className="rounded bg-blue-700 px-3 py-2 text-white disabled:opacity-50"
              >
                Confirm brief
              </button>
            )}
          </div>
        )}
      </form>
    </>
  );
}
