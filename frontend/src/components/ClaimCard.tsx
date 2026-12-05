import type { Claim, ClaimSourceView } from "@/api/evidence";

const STATUS_LABEL = new Map<string, string>(
  Object.entries({
    verified: "Verified",
    unverified: "Unverified",
    contradicted: "Contradicted",
    stale: "Stale",
  }),
);
const REASON_TEXT = new Map<string, string>(
  Object.entries({
    quote_not_found: "the quote was not found in the page",
    paragraph_missing: "the cited paragraph does not exist",
    snapshot_not_in_run: "the page is not part of this run",
    quote_too_short: "the quote is too short to prove anything",
    quote_too_long: "the quote is too long",
  }),
);
const KIND_LABEL = new Map<string, string>(
  Object.entries({
    fact: "fact",
    statistic: "statistic",
    pricing: "pricing",
    opinion: "opinion",
    comparison: "comparison",
  }),
);

export function reasonText(reason: string | null | undefined): string {
  return reason ? (REASON_TEXT.get(reason) ?? reason.replaceAll("_", " ")) : "";
}

/** One claim: status in words (never colour alone), badges, and a button per source quote. */
export function ClaimCard({
  claim,
  onOpen,
}: {
  claim: Claim;
  onOpen: (claim: Claim, source: ClaimSourceView) => void;
}) {
  const bad = claim.status === "unverified";
  return (
    <li
      className={`rounded border p-3 ${bad ? "border-red-700 bg-red-50" : "border-neutral-300"}`}
      data-testid="claim"
      data-status={claim.status}
    >
      <p className="font-medium">{claim.statement}</p>
      <p className="mt-1 flex flex-wrap items-center gap-2 text-sm">
        <span className={bad ? "font-semibold text-red-800" : "font-semibold"}>
          {STATUS_LABEL.get(claim.status) ?? claim.status}
        </span>
        <span>· {KIND_LABEL.get(claim.kind) ?? claim.kind}</span>
        <span>
          · confidence <strong>{claim.confidence}</strong>
        </span>
        <span>· best tier {claim.best_tier}</span>
        {claim.stale && <span className="rounded bg-amber-100 px-1">stale</span>}
        {claim.undated && (
          <span className="rounded bg-neutral-200 px-1" title="The source has no publish date">
            undated
          </span>
        )}
        {claim.contradicted && <span className="rounded bg-orange-100 px-1">contradicted</span>}
        {claim.merged_count > 0 && <span>· +{claim.merged_count} merged duplicates</span>}
      </p>
      {bad && (
        <p className="mt-1 text-sm text-red-800" data-testid="reason">
          Not verified: {reasonText(claim.unverified_reason)}.
        </p>
      )}
      <ul className="mt-2 space-y-1" aria-label="Sources">
        {claim.sources.map((s) => (
          <li key={s.snapshot_id} className="text-sm">
            <span className="break-all">{s.title || s.url}</span>{" "}
            <span className="text-neutral-700">
              ({s.tier}
              {s.published_at ? `, ${s.published_at}` : ""})
            </span>{" "}
            <button
              type="button"
              onClick={() => {
                onOpen(claim, s);
              }}
              className="text-blue-800 underline"
              aria-label={`View quote from ${s.title || s.url}`}
            >
              View quote
            </button>
          </li>
        ))}
      </ul>
    </li>
  );
}
