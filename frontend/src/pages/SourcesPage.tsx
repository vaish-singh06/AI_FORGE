import { type SyntheticEvent, useId, useState } from "react";
import { Link, useParams } from "react-router";

import { useSearch } from "@/api/search";
import {
  type Source,
  useFetchSources,
  useParagraphs,
  useRetrievalSettings,
  useRunSources,
  useSnapshot,
  useUpdateRetrievalSettings,
} from "@/api/sources";
import { usePageTitle } from "@/lib/usePageTitle";

const MAX_URLS = 5;
const TIER_HELP = new Map<string, string>(
  Object.entries({
    T1: "T1 – official docs, standards, vendor pricing, research",
    T2: "T2 – established media, engineering blogs, code hosts",
    T3: "T3 – forums, Q&A, personal blogs",
    T4: "T4 – unknown or low quality (not used as evidence by default)",
  }),
);
const REASONS = new Map<string, string>(
  Object.entries({
    budget: "fetch budget used up",
    robots: "the site's robots.txt does not allow it",
    private_address: "private or internal address",
    bad_url: "not a valid web address",
    js_required: "needs JavaScript",
    paywall: "behind a paywall",
    too_short: "too little text",
    not_found: "page not found",
    blocked: "the site refused",
    timeout: "took too long",
    no_text: "no readable text",
  }),
);

function reasonText(reason: string | null | undefined): string {
  if (!reason) return "";
  return REASONS.get(reason) ?? reason.replaceAll("_", " ");
}

/** The run's retrieval settings: fetch budget and the JavaScript renderer opt-in. */
function RetrievalSettingsForm({ runId }: { runId: string }) {
  const settings = useRetrievalSettings(runId);
  const update = useUpdateRetrievalSettings(runId);
  const [budget, setBudget] = useState<string | null>(null);
  if (settings.isPending) return <p role="status">Loading settings…</p>;
  if (settings.isError) return null;
  const s = settings.data;

  const onSubmit = (e: SyntheticEvent) => {
    e.preventDefault();
    if (budget === null) return;
    update.mutate(
      { fetch_budget: Number(budget) },
      {
        onSuccess: () => {
          setBudget(null);
        },
      },
    );
  };

  return (
    <section aria-labelledby="settings-heading" className="rounded border p-4">
      <h2 id="settings-heading" className="text-lg font-semibold">
        Fetch settings
      </h2>
      <p className="mt-1" data-testid="budget-used">
        Pages fetched: {s.fetches_used} of {s.fetch_budget}
      </p>
      <form onSubmit={onSubmit} className="mt-2 flex flex-wrap items-end gap-2">
        <div>
          <label htmlFor="fetch-budget" className="block text-sm font-medium">
            Fetch budget (pages)
          </label>
          <input
            id="fetch-budget"
            type="number"
            min={0}
            max={1000}
            required
            value={budget ?? String(s.fetch_budget)}
            onChange={(e) => {
              setBudget(e.target.value);
            }}
            className="mt-1 w-32 rounded border border-neutral-400 p-2"
          />
        </div>
        <button
          type="submit"
          disabled={budget === null || update.isPending}
          className="rounded bg-blue-700 px-3 py-2 text-white disabled:opacity-50"
        >
          Save budget
        </button>
      </form>
      <div className="mt-3">
        <label className="flex items-start gap-2">
          <input
            type="checkbox"
            checked={s.js_renderer_opt_in}
            onChange={(e) => {
              update.mutate({ js_renderer_opt_in: e.target.checked });
            }}
            aria-describedby="renderer-help"
            className="mt-1"
          />
          <span>Read JavaScript-only pages with a renderer</span>
        </label>
        <p id="renderer-help" className="ml-6 text-sm text-neutral-700">
          Pages that only show text after running JavaScript are sent to Jina Reader, a third-party
          service, using your own key.{" "}
          {!s.renderer_key_saved && (
            <>
              No renderer key is saved, so this has no effect.{" "}
              <Link to="/settings/providers" className="underline">
                Add a Jina Reader key
              </Link>
              .
            </>
          )}
        </p>
      </div>
      {update.isError && (
        <p role="alert" className="mt-2 text-red-700">
          {update.error.message}
        </p>
      )}
    </section>
  );
}

/** Fetch up to five pages into the run. */
function FetchForm({ runId }: { runId: string }) {
  const fetchSources = useFetchSources(runId);
  const [text, setText] = useState("");
  const urls = text
    .split(/\s+/)
    .map((u) => u.trim())
    .filter(Boolean);

  const onSubmit = (e: SyntheticEvent) => {
    e.preventDefault();
    if (urls.length === 0 || urls.length > MAX_URLS) return;
    fetchSources.mutate(urls, {
      onSuccess: () => {
        setText("");
      },
    });
  };

  return (
    <section aria-labelledby="fetch-heading" className="rounded border p-4">
      <h2 id="fetch-heading" className="text-lg font-semibold">
        Fetch pages
      </h2>
      <form onSubmit={onSubmit} className="mt-2 space-y-2">
        <label htmlFor="fetch-urls" className="block text-sm font-medium">
          Web addresses, one per line (up to {MAX_URLS})
        </label>
        <textarea
          id="fetch-urls"
          rows={3}
          value={text}
          aria-describedby="fetch-help"
          onChange={(e) => {
            setText(e.target.value);
          }}
          className="w-full rounded border border-neutral-400 p-2 font-mono text-sm"
        />
        <p id="fetch-help" className="text-sm text-neutral-700">
          FORGE reads only public pages and respects robots.txt. Pages already in this run, or read
          in the last 7 days, are reused without counting towards the budget.
        </p>
        {urls.length > MAX_URLS && (
          <p role="alert" className="text-red-700">
            At most {MAX_URLS} addresses at a time.
          </p>
        )}
        <button
          type="submit"
          disabled={urls.length === 0 || urls.length > MAX_URLS || fetchSources.isPending}
          className="rounded bg-blue-700 px-3 py-2 text-white disabled:opacity-50"
        >
          {fetchSources.isPending ? "Fetching…" : "Fetch pages"}
        </button>
      </form>
      {fetchSources.isError && (
        <p role="alert" className="mt-2 text-red-700">
          {fetchSources.error.message}
        </p>
      )}
      {fetchSources.data && (
        <ul className="mt-3 space-y-1" aria-label="Fetch results" data-testid="fetch-results">
          {fetchSources.data.map((r) => (
            <li key={r.url} className="text-sm">
              <span className="font-mono break-all">{r.url}</span>: <strong>{r.status}</strong>
              {r.cached && " (reused)"}
              {r.reason && ` – ${reasonText(r.reason)}`}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Search console: a test search with the user's own providers (no model, no run stage). */
function SearchConsole({ runId }: { runId: string }) {
  const search = useSearch();
  const fetchSources = useFetchSources(runId);
  const [query, setQuery] = useState("");

  const onSubmit = (e: SyntheticEvent) => {
    e.preventDefault();
    const q = query.trim();
    if (q.length >= 2) search.mutate({ query: q, n: 10, run_id: runId });
  };

  return (
    <section aria-labelledby="console-heading" className="rounded border p-4">
      <h2 id="console-heading" className="text-lg font-semibold">
        Search console
      </h2>
      <form onSubmit={onSubmit} className="mt-2 flex flex-wrap items-end gap-2">
        <div className="grow">
          <label htmlFor="console-query" className="block text-sm font-medium">
            Search query
          </label>
          <input
            id="console-query"
            type="search"
            minLength={2}
            maxLength={400}
            required
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
            }}
            className="mt-1 w-full rounded border border-neutral-400 p-2"
          />
        </div>
        <button
          type="submit"
          disabled={search.isPending}
          className="rounded bg-blue-700 px-3 py-2 text-white disabled:opacity-50"
        >
          {search.isPending ? "Searching…" : "Search"}
        </button>
      </form>
      <p className="mt-1 text-sm text-neutral-700">
        Each search costs about a cent with your key and counts towards this run&apos;s cost cap.{" "}
        <Link to="/settings/providers" className="underline">
          Manage search keys
        </Link>
      </p>
      {search.isError && (
        <p role="alert" className="mt-2 text-red-700">
          {search.error.message}
        </p>
      )}
      {search.data && (
        <div className="mt-3" aria-live="polite">
          {search.data.warnings.map((w) => (
            <p
              key={w}
              role="status"
              className="mb-1 rounded border border-amber-400 bg-amber-50 p-2 text-sm"
              data-testid="search-warning"
            >
              Fell back from {w.split(":")[0]}: {w.split(":").slice(1).join(":").trim()}
            </p>
          ))}
          <p className="text-sm" data-testid="search-provider">
            {search.data.results.length} results from <strong>{search.data.provider}</strong>
          </p>
          <ol className="mt-2 space-y-2" aria-label="Search results">
            {search.data.results.map((r) => (
              <li key={r.url} className="rounded border p-2" data-testid="search-result">
                <span className="mr-2 text-sm text-neutral-600">#{r.rank}</span>
                <strong>{r.title || r.url}</strong>{" "}
                <span className="text-sm text-neutral-600">({r.provider})</span>
                <p className="font-mono text-xs break-all text-neutral-700">{r.url}</p>
                {r.snippet && <p className="text-sm">{r.snippet}</p>}
                <button
                  type="button"
                  onClick={() => {
                    fetchSources.mutate([r.url]);
                  }}
                  className="mt-1 text-sm text-blue-800 underline"
                  aria-label={`Fetch into run: ${r.title || r.url}`}
                >
                  Fetch into run
                </button>
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  );
}

/** Clean text of one snapshot with paragraph numbers. Text only: never HTML. */
function SnapshotPanel({
  runId,
  snapshotId,
  onClose,
}: {
  runId: string;
  snapshotId: string;
  onClose: () => void;
}) {
  const snap = useSnapshot(runId, snapshotId);
  const paras = useParagraphs(runId, snapshotId);
  const headingId = useId();
  if (snap.isPending || paras.isPending) return <p role="status">Loading text…</p>;
  if (snap.isError || paras.isError) return <p role="alert">This snapshot could not be loaded.</p>;
  const source = snap.data.sources[0];

  return (
    <section
      aria-labelledby={headingId}
      className="rounded border border-neutral-400 p-4"
      data-testid="snapshot-panel"
    >
      <div className="flex flex-wrap items-baseline gap-2">
        <h2 id={headingId} className="text-lg font-semibold" tabIndex={-1}>
          {source?.title ?? "Snapshot"}
        </h2>
        <button type="button" onClick={onClose} className="ml-auto text-sm underline">
          Close text
        </button>
      </div>
      <p className="text-sm text-neutral-700">
        {snap.data.word_count} words · snapshot{" "}
        <code className="break-all" data-testid="snapshot-id">
          {snap.data.id}
        </code>
      </p>
      <ol className="mt-3 space-y-3" aria-label="Paragraphs">
        {paras.data.map((p) => (
          <li key={p.n} id={`p${String(p.n)}`} className="flex gap-3">
            <span className="w-10 shrink-0 text-right font-mono text-sm text-neutral-600">
              p{p.n}
            </span>
            <p className="whitespace-pre-wrap">{p.text}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}

function SourceRow({ s, onOpen }: { s: Source; onOpen: (id: string) => void }) {
  return (
    <tr className="border-t align-top" data-testid="source-row">
      <td className="p-2">
        <span className="block font-medium">{s.title ?? s.url}</span>
        <span className="font-mono text-xs break-all text-neutral-700">{s.url}</span>
      </td>
      <td className="p-2">
        <abbr title={`${TIER_HELP.get(s.tier) ?? s.tier} (rule: ${s.tier_rule})`}>{s.tier}</abbr>
      </td>
      <td className="p-2">{s.published_at ?? "unknown"}</td>
      <td className="p-2">
        {s.status === "ok" ? "ok" : `unavailable – ${reasonText(s.reason)}`}
        {s.cached && <span className="block text-xs text-neutral-600">reused</span>}
      </td>
      <td className="p-2 text-right">{s.word_count ?? "–"}</td>
      <td className="p-2">{s.extractor ?? "–"}</td>
      <td className="p-2">
        {s.snapshot_id ? (
          <button
            type="button"
            onClick={() => {
              onOpen(s.snapshot_id ?? "");
            }}
            className="text-blue-800 underline"
            aria-label={`View text of ${s.title ?? s.url}`}
          >
            View text
          </button>
        ) : (
          "–"
        )}
      </td>
    </tr>
  );
}

export function SourcesPage() {
  const { runId = "" } = useParams();
  usePageTitle("Sources");
  const sources = useRunSources(runId);
  const [tier, setTier] = useState("");
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  if (sources.isPending) return <p role="status">Loading sources…</p>;
  if (sources.isError) return <p role="alert">Run not found.</p>;
  const rows = sources.data.filter(
    (s) => (!tier || s.tier === tier) && (!status || s.status === status),
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Sources</h1>
        <p className="mt-1">
          <Link to={`/runs/${runId}`} className="underline">
            Back to the run
          </Link>
        </p>
      </div>
      <RetrievalSettingsForm runId={runId} />
      <SearchConsole runId={runId} />
      <FetchForm runId={runId} />
      <section aria-labelledby="sources-heading">
        <h2 id="sources-heading" className="text-lg font-semibold">
          Pages in this run
        </h2>
        <div className="mt-2 flex flex-wrap gap-4">
          <div>
            <label htmlFor="filter-tier" className="block text-sm font-medium">
              Tier
            </label>
            <select
              id="filter-tier"
              value={tier}
              onChange={(e) => {
                setTier(e.target.value);
              }}
              className="mt-1 rounded border border-neutral-400 p-2"
            >
              <option value="">All tiers</option>
              {["T1", "T2", "T3", "T4"].map((t) => (
                <option key={t} value={t}>
                  {TIER_HELP.get(t)}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="filter-status" className="block text-sm font-medium">
              Status
            </label>
            <select
              id="filter-status"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
              }}
              className="mt-1 rounded border border-neutral-400 p-2"
            >
              <option value="">All</option>
              <option value="ok">Readable</option>
              <option value="unavailable">Unavailable</option>
            </select>
          </div>
        </div>
        {sources.data.length === 0 ? (
          <p className="mt-2">No pages yet. Search above or paste web addresses to fetch.</p>
        ) : (
          <div className="mt-2 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">
                Pages in this run: {rows.length} of {sources.data.length} shown
              </caption>
              <thead>
                <tr>
                  <th scope="col" className="p-2">
                    Page
                  </th>
                  <th scope="col" className="p-2">
                    Tier
                  </th>
                  <th scope="col" className="p-2">
                    Published
                  </th>
                  <th scope="col" className="p-2">
                    Status
                  </th>
                  <th scope="col" className="p-2 text-right">
                    Words
                  </th>
                  <th scope="col" className="p-2">
                    Extractor
                  </th>
                  <th scope="col" className="p-2">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((s) => (
                  <SourceRow key={s.id} s={s} onOpen={setOpen} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {open && (
        <SnapshotPanel
          runId={runId}
          snapshotId={open}
          onClose={() => {
            setOpen(null);
          }}
        />
      )}
    </div>
  );
}
