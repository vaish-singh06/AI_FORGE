import { useEffect, useId, useRef, useState } from "react";
import { Link, useParams } from "react-router";

import {
  type Claim,
  type ClaimFilters,
  type ClaimSourceView,
  NO_FILTERS,
  PAGE,
  useClaims,
  useContradictions,
  useMissions,
  useResearchSettings,
  useUpdateResearchSettings,
} from "@/api/evidence";
import { useParagraphs } from "@/api/sources";
import { ClaimCard, reasonText } from "@/components/ClaimCard";
import { QuoteHighlight } from "@/components/QuoteHighlight";
import { usePageTitle } from "@/lib/usePageTitle";

const MISSION_NAMES = new Map<string, string>(
  Object.entries({
    A: "Market and competitors",
    B: "Users and problem",
    C: "Technical approach",
    D: "Services and integrations",
    E: "Risks and compliance",
    F: "Reuse",
  }),
);
const TABS = [
  ["claims", "Claims"],
  ["contradictions", "Contradictions"],
  ["missions", "Scouts"],
] as const;
type Tab = (typeof TABS)[number][0];

interface Opened {
  claim: Claim;
  source: ClaimSourceView;
}

/** The cited paragraphs (and one either side) of a snapshot with the checked quote marked. */
function QuotePanel({
  runId,
  opened,
  onClose,
}: {
  runId: string;
  opened: Opened;
  onClose: () => void;
}) {
  const { source, claim } = opened;
  const paras = useParagraphs(runId, source.snapshot_id);
  const headingId = useId();
  const headingRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    headingRef.current?.focus();
  }, []);
  const cited = new Set(source.paragraphs);
  const near = new Set(source.paragraphs.flatMap((n) => [n - 1, n, n + 1]));
  return (
    <section
      aria-labelledby={headingId}
      className="rounded border border-neutral-500 p-4"
      data-testid="quote-panel"
    >
      <div className="flex flex-wrap items-baseline gap-2">
        <h2 id={headingId} ref={headingRef} tabIndex={-1} className="text-lg font-semibold">
          Quote from {source.title || source.url}
        </h2>
        <button type="button" onClick={onClose} className="ml-auto text-sm underline">
          Close quote
        </button>
      </div>
      <p className="mt-1 text-sm">
        Claim: <em>{claim.statement}</em>
      </p>
      <p className="text-sm" data-testid="quote-status">
        {source.verified
          ? `The quote was found in the page (match ${String(source.match_score)}%).`
          : "The quote was not found in the page."}
      </p>
      <blockquote className="mt-2 border-l-4 border-neutral-400 pl-3" data-testid="quote-text">
        {source.cited_text}
      </blockquote>
      {paras.isPending && <p role="status">Loading text…</p>}
      {paras.isError && <p role="alert">The page text could not be loaded.</p>}
      {paras.data && (
        <ol className="mt-3 space-y-2" aria-label="Page text around the quote">
          {paras.data
            .filter((p) => near.has(p.n))
            .map((p) => (
              <li key={p.n} className="flex gap-3">
                <span className="w-10 shrink-0 text-right font-mono text-sm text-neutral-600">
                  p{p.n}
                </span>
                <p className={`whitespace-pre-wrap ${cited.has(p.n) ? "" : "text-neutral-600"}`}>
                  <QuoteHighlight
                    text={p.text}
                    paragraphStart={p.char_start}
                    quoteStart={source.verified ? source.start_char : null}
                    quoteEnd={source.verified ? source.end_char : null}
                  />
                </p>
              </li>
            ))}
        </ol>
      )}
    </section>
  );
}

function Select({
  id,
  label,
  value,
  options,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  options: [string, string][];
  onChange: (v: string) => void;
}) {
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      <select
        id={id}
        value={value}
        onChange={(e) => {
          onChange(e.target.value);
        }}
        className="mt-1 rounded border border-neutral-400 p-2"
      >
        <option value="">All</option>
        {options.map(([v, text]) => (
          <option key={v} value={v}>
            {text}
          </option>
        ))}
      </select>
    </div>
  );
}

function ClaimsTab({
  runId,
  onOpen,
}: {
  runId: string;
  onOpen: (c: Claim, s: ClaimSourceView) => void;
}) {
  const [filters, setFilters] = useState<ClaimFilters>(NO_FILTERS);
  const [offset, setOffset] = useState(0);
  const claims = useClaims(runId, filters, offset);
  const set = (key: keyof ClaimFilters) => (v: string) => {
    setFilters({ ...filters, [key]: v });
    setOffset(0);
  };
  const items = claims.data?.items ?? [];
  const groups = [...new Set(items.map((c) => c.mission))];
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-4">
        <Select
          id="f-mission"
          label="Mission"
          value={filters.mission}
          onChange={set("mission")}
          options={[...MISSION_NAMES].map(([k, v]) => [k, `${k} – ${v}`])}
        />
        <Select
          id="f-status"
          label="Status"
          value={filters.status}
          onChange={set("status")}
          options={[
            ["verified", "Verified"],
            ["unverified", "Unverified"],
            ["contradicted", "Contradicted"],
            ["stale", "Stale"],
          ]}
        />
        <Select
          id="f-tier"
          label="Source tier"
          value={filters.tier}
          onChange={set("tier")}
          options={["T1", "T2", "T3", "T4"].map((t) => [t, t])}
        />
        <Select
          id="f-kind"
          label="Kind"
          value={filters.kind}
          onChange={set("kind")}
          options={["fact", "statistic", "pricing", "opinion", "comparison"].map((k) => [k, k])}
        />
      </div>
      {claims.isPending && <p role="status">Loading claims…</p>}
      {claims.isError && <p role="alert">Claims could not be loaded.</p>}
      {claims.data && (
        <p aria-live="polite" data-testid="claim-count">
          {claims.data.total} claims
        </p>
      )}
      {claims.data?.total === 0 && <p>No claims match. Research may not have run yet.</p>}
      {groups.map((m) => (
        <section key={m} aria-labelledby={`mission-${m}`}>
          <h2 id={`mission-${m}`} className="text-lg font-semibold">
            Mission {m}: {MISSION_NAMES.get(m)}
          </h2>
          <ul className="mt-2 space-y-2">
            {items
              .filter((c) => c.mission === m)
              .map((c) => (
                <ClaimCard key={c.id} claim={c} onOpen={onOpen} />
              ))}
          </ul>
        </section>
      ))}
      {claims.data && claims.data.total > PAGE && (
        <div className="flex gap-3">
          <button
            type="button"
            disabled={offset === 0}
            onClick={() => {
              setOffset(Math.max(0, offset - PAGE));
            }}
            className="rounded border px-3 py-1 disabled:opacity-50"
          >
            Previous
          </button>
          <button
            type="button"
            disabled={offset + PAGE >= claims.data.total}
            onClick={() => {
              setOffset(offset + PAGE);
            }}
            className="rounded border px-3 py-1 disabled:opacity-50"
          >
            Next
          </button>
        </div>
      )}
    </div>
  );
}

function ContradictionsTab({
  runId,
  onOpen,
}: {
  runId: string;
  onOpen: (c: Claim, s: ClaimSourceView) => void;
}) {
  const list = useContradictions(runId);
  if (list.isPending) return <p role="status">Loading contradictions…</p>;
  if (list.isError) return <p role="alert">Contradictions could not be loaded.</p>;
  if (list.data.length === 0) return <p>No contradictions found.</p>;
  return (
    <ul className="space-y-4">
      {list.data.map((c) => (
        <li key={c.id} className="rounded border p-3" data-testid="contradiction">
          <p className="font-medium">
            {c.reason}{" "}
            <span className="text-sm font-normal text-neutral-700">
              (found by {c.detected_by === "rule" ? "a rule" : "the model"})
            </span>
          </p>
          <ul className="mt-2 grid gap-3 md:grid-cols-2" aria-label="Both claims">
            <ClaimCard claim={c.a} onOpen={onOpen} />
            <ClaimCard claim={c.b} onOpen={onOpen} />
          </ul>
        </li>
      ))}
    </ul>
  );
}

function MissionsTab({ runId }: { runId: string }) {
  const list = useMissions(runId);
  const settings = useResearchSettings(runId);
  const update = useUpdateResearchSettings(runId);
  const [share, setShare] = useState("");
  const [mission, setMission] = useState("D");
  if (list.isPending) return <p role="status">Loading scouts…</p>;
  if (list.isError) return <p role="alert">Scouts could not be loaded.</p>;
  return (
    <div className="space-y-4">
      {list.data.length === 0 && <p>Research has not started.</p>}
      <ul className="space-y-2">
        {list.data.map((m) => (
          <li key={m.scout} className="rounded border p-3" data-testid="scout">
            <p className="font-medium">
              Scout {m.scout}: {m.missions.map((x) => MISSION_NAMES.get(x)).join(" + ")}
            </p>
            <p className="text-sm">
              {m.status === "budget_reached" ? "Budget reached" : m.status} · {m.claims} claims ·{" "}
              {m.sources_read} sources read · {m.pages_used} of {m.budget_pages} pages · US$
              {m.spent_usd} of US${m.budget_usd}
            </p>
            {m.unanswered.length > 0 && (
              <p className="text-sm text-neutral-700">
                Still unanswered: {m.unanswered.join(" · ")}
              </p>
            )}
          </li>
        ))}
      </ul>
      {settings.data && (
        <form
          className="flex flex-wrap items-end gap-2 rounded border p-3"
          onSubmit={(e) => {
            e.preventDefault();
            update.mutate({ [mission]: Number(share) });
          }}
        >
          <Select
            id="share-mission"
            label="Mission budget share"
            value={mission}
            onChange={(v) => {
              setMission(v || "D");
            }}
            options={[...MISSION_NAMES].map(([k, v]) => [k, `${k} – ${v}`])}
          />
          <div>
            <label htmlFor="share-value" className="block text-sm font-medium">
              Share of the budget (0 to 1)
            </label>
            <input
              id="share-value"
              type="number"
              min={0}
              max={1}
              step={0.01}
              required
              disabled={settings.data.locked}
              value={share}
              placeholder={String(
                new Map(Object.entries(settings.data.budget_shares)).get(mission) ?? "",
              )}
              onChange={(e) => {
                setShare(e.target.value);
              }}
              className="mt-1 w-28 rounded border border-neutral-400 p-2"
            />
          </div>
          <button
            type="submit"
            disabled={settings.data.locked || update.isPending}
            className="rounded bg-blue-700 px-3 py-2 text-white disabled:opacity-50"
          >
            Save share
          </button>
          {settings.data.locked && (
            <p className="text-sm text-neutral-700">Locked: research has started.</p>
          )}
          {update.isError && <p role="alert">{update.error.message}</p>}
        </form>
      )}
    </div>
  );
}

export function EvidencePage() {
  const { runId = "" } = useParams();
  usePageTitle("Evidence");
  const [tab, setTab] = useState<Tab>("claims");
  const [opened, setOpened] = useState<Opened | null>(null);
  const onOpen = (claim: Claim, source: ClaimSourceView) => {
    setOpened({ claim, source });
  };
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Evidence</h1>
        <p className="mt-1">
          <Link to={`/runs/${runId}`} className="underline">
            Back to the run
          </Link>
        </p>
      </div>
      <div role="tablist" aria-label="Evidence views" className="flex gap-2">
        {TABS.map(([t, label]) => (
          <button
            key={t}
            type="button"
            role="tab"
            id={`tab-${t}`}
            aria-selected={tab === t}
            aria-controls={`panel-${t}`}
            onClick={() => {
              setTab(t);
            }}
            className={`rounded border px-3 py-1 ${tab === t ? "border-blue-700 bg-blue-50 font-semibold" : "border-neutral-400"}`}
          >
            {label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === "claims" && <ClaimsTab runId={runId} onOpen={onOpen} />}
        {tab === "contradictions" && <ContradictionsTab runId={runId} onOpen={onOpen} />}
        {tab === "missions" && <MissionsTab runId={runId} />}
      </div>
      {opened && (
        <QuotePanel
          runId={runId}
          opened={opened}
          onClose={() => {
            setOpened(null);
          }}
        />
      )}
    </div>
  );
}

export { reasonText };
