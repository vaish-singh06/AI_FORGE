import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { USER, fakeApi, healthRoutes, renderApp } from "@/test/fakeApi";

const RUN = "11111111-1111-4111-8111-111111111111";
const SID = "a".repeat(64);
const base = `/api/v1/runs/${RUN}`;
const signedIn = { ...healthRoutes, "GET /api/v1/auth/me": () => ({ json: USER }) };

const TEXT = "Intro line.\n\nSplitEasy Pro costs ₹499 per month.";
const START = TEXT.indexOf("SplitEasy Pro costs ₹499");
const SOURCE = {
  snapshot_id: SID,
  paragraphs: [2],
  cited_text: "SplitEasy Pro costs ₹499",
  start_char: START,
  end_char: START + "SplitEasy Pro costs ₹499".length,
  match_score: 100,
  verified: true,
  url: "https://pricing.example/p",
  title: "SplitEasy pricing",
  tier: "T1",
  published_at: "2026-10-01",
};
const evil = '<img src=x onerror="window.__pwned=1"> and <b>bold</b>';
const GOOD = {
  id: "c1",
  mission: "A",
  statement: "SplitEasy Pro costs ₹499 per month.",
  kind: "pricing",
  status: "verified",
  confidence: "high",
  best_tier: "T1",
  published_at: "2026-10-01",
  stale: false,
  undated: false,
  contradicted: false,
  unverified_reason: null,
  merged_count: 1,
  sources: [SOURCE],
};
const BAD = {
  ...GOOD,
  id: "c2",
  mission: "B",
  statement: evil,
  status: "unverified",
  confidence: "low",
  best_tier: "T3",
  unverified_reason: "quote_not_found",
  undated: true,
  sources: [{ ...SOURCE, verified: false, cited_text: evil, start_char: null, end_char: null }],
};
const OTHER = {
  ...GOOD,
  id: "c3",
  statement: "SplitEasy Pro costs ₹599 per month.",
  contradicted: true,
};

function page(items: unknown[]) {
  return { json: { items, total: items.length, offset: 0, limit: 100 } };
}
function routes(extra: Record<string, () => unknown> = {}) {
  return {
    ...signedIn,
    [`GET ${base}/claims`]: () => page([GOOD, BAD]),
    [`GET ${base}/contradictions`]: () => ({
      json: [
        {
          id: "x1",
          mission: "A",
          reason: "Different numbers",
          detected_by: "rule",
          status: "open",
          a: { ...GOOD, contradicted: true },
          b: OTHER,
        },
      ],
    }),
    [`GET ${base}/missions`]: () => ({
      json: [
        {
          scout: "D",
          missions: ["D"],
          status: "budget_reached",
          rounds: 1,
          budget_usd: "0.01",
          spent_usd: "0.009",
          budget_pages: 3,
          pages_used: 3,
          sources_read: 3,
          claims: 4,
          dropped_claims: 0,
          questions: [],
          unanswered: ["Which SMS provider?"],
        },
      ],
    }),
    [`GET ${base}/research`]: () => ({
      json: {
        budget_shares: { A: 0.25, B: 0.15, C: 0.2, D: 0.15, E: 0.15, F: 0.1 },
        locked: false,
      },
    }),
    [`GET ${base}/snapshots/${SID}/paragraphs`]: () => ({
      json: [
        { snapshot_id: SID, n: 1, text: "Intro line.", char_start: 0, char_end: 13 },
        {
          snapshot_id: SID,
          n: 2,
          text: "SplitEasy Pro costs ₹499 per month.",
          char_start: 13,
          char_end: TEXT.length,
        },
      ],
    }),
    ...extra,
  } as never;
}

beforeEach(() => {
  document.cookie = "forge_csrf=tok123";
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("EvidencePage", () => {
  it("groups claims by mission and shows unverified ones with the reason in words", async () => {
    fakeApi(routes());
    renderApp(`/runs/${RUN}/evidence`);
    expect(await screen.findByRole("heading", { name: "Evidence" })).toBeInTheDocument();
    const cards = await screen.findAllByTestId("claim");
    expect(cards).toHaveLength(2);
    expect(
      screen.getByRole("heading", { name: /Mission A: Market and competitors/ }),
    ).toBeVisible();
    expect(screen.getByRole("heading", { name: /Mission B: Users and problem/ })).toBeVisible();
    const bad = cards.find((c) => c.dataset["status"] === "unverified");
    if (!bad) throw new Error("no unverified card");
    expect(within(bad).getByText("Unverified")).toBeInTheDocument();
    expect(within(bad).getByTestId("reason")).toHaveTextContent(
      "Not verified: the quote was not found in the page.",
    );
    expect(within(bad).getByText("undated")).toBeInTheDocument();
    expect(within(cards[0]!).getByText(/\+1 merged duplicates/)).toBeInTheDocument();
    expect(bad.querySelector("img")).toBeNull(); // claim text is text, never HTML
    expect(within(bad).getByText(evil)).toBeInTheDocument();
    expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined();
  });

  it("sends the filters to the API and resets paging", async () => {
    const { calls } = fakeApi(routes());
    renderApp(`/runs/${RUN}/evidence`);
    await screen.findAllByTestId("claim");
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "unverified" } });
    fireEvent.change(screen.getByLabelText("Source tier"), { target: { value: "T3" } });
    await waitFor(() => {
      const last = calls.filter((c) => c.path.includes("/claims")).at(-1);
      expect(last?.path).toContain("status=unverified");
      expect(last?.path).toContain("tier=T3");
      expect(last?.path).toContain("offset=0");
    });
  });

  it("opens a claim's quote with the checked text marked, as text only", async () => {
    fakeApi(routes());
    renderApp(`/runs/${RUN}/evidence`);
    const [card] = await screen.findAllByTestId("claim");
    fireEvent.click(
      within(card!).getByRole("button", {
        name: "View quote from SplitEasy pricing",
      }),
    );
    const panel = await screen.findByTestId("quote-panel");
    expect(await within(panel).findByTestId("quote-mark")).toHaveTextContent(
      "SplitEasy Pro costs ₹499",
    );
    expect(within(panel).getByTestId("quote-status")).toHaveTextContent("match 100%");
    expect(within(panel).getByText("p1")).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: "Close quote" }));
    expect(screen.queryByTestId("quote-panel")).not.toBeInTheDocument();
  });

  it("does not highlight a quote that was not found, and shows it literally", async () => {
    fakeApi(routes());
    renderApp(`/runs/${RUN}/evidence`);
    const cards = await screen.findAllByTestId("claim");
    const bad = cards.find((c) => c.dataset["status"] === "unverified")!;
    fireEvent.click(within(bad).getByRole("button", { name: /View quote/ }));
    const panel = await screen.findByTestId("quote-panel");
    expect(within(panel).getByTestId("quote-status")).toHaveTextContent("not found");
    expect(within(panel).getByTestId("quote-text")).toHaveTextContent(evil);
    expect(panel.querySelector("mark")).toBeNull();
    expect(panel.querySelector("img")).toBeNull();
  });

  it("shows both sides of a contradiction side by side", async () => {
    fakeApi(routes());
    renderApp(`/runs/${RUN}/evidence`);
    fireEvent.click(await screen.findByRole("tab", { name: "Contradictions" }));
    const item = await screen.findByTestId("contradiction");
    expect(within(item).getByText(/Different numbers/)).toBeInTheDocument();
    expect(within(item).getByText(/₹499 per month/)).toBeInTheDocument();
    expect(within(item).getByText(/₹599 per month/)).toBeInTheDocument();
    expect(within(item).getAllByRole("button", { name: /View quote/ })).toHaveLength(2);
  });

  it("lists scouts with budget status and saves a mission share", async () => {
    const { calls } = fakeApi(
      routes({
        [`PATCH ${base}/research`]: () => ({ json: { budget_shares: { D: 0.01 }, locked: false } }),
      }),
    );
    renderApp(`/runs/${RUN}/evidence`);
    fireEvent.click(await screen.findByRole("tab", { name: "Scouts" }));
    const scout = await screen.findByTestId("scout");
    expect(scout).toHaveTextContent("Budget reached");
    expect(scout).toHaveTextContent("Which SMS provider?");
    fireEvent.change(await screen.findByLabelText("Share of the budget (0 to 1)"), {
      target: { value: "0.01" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save share" }));
    await waitFor(() => {
      const patch = calls.find((c) => c.method === "PATCH");
      expect(patch?.body).toEqual({ budget_shares: { D: 0.01 } });
    });
  });

  it("shows an empty state", async () => {
    fakeApi(routes({ [`GET ${base}/claims`]: () => page([]) }));
    renderApp(`/runs/${RUN}/evidence`);
    expect(await screen.findByText(/No claims match/)).toBeInTheDocument();
  });
});
