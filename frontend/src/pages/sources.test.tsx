import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { USER, fakeApi, healthRoutes, renderApp } from "@/test/fakeApi";

const RUN = "11111111-1111-4111-8111-111111111111";
const SID = "a".repeat(64);
const base = `/api/v1/runs/${RUN}`;
const signedIn = { ...healthRoutes, "GET /api/v1/auth/me": () => ({ json: USER }) };

const SOURCE = {
  id: "s1",
  url: "https://docs.python.org/3/",
  final_url: "https://docs.python.org/3/",
  title: "Python docs",
  author: null,
  published_at: null,
  date_source: "unknown",
  extractor: "trafilatura",
  fetched_at: "2026-12-05T10:00:00Z",
  tier: "T1",
  tier_rule: "exact:docs.python.org",
  status: "ok",
  reason: null,
  snapshot_id: SID,
  word_count: 120,
  cached: false,
  evidence: true,
};
const SPA = {
  ...SOURCE,
  id: "s2",
  url: "https://app.example/spa",
  title: "App",
  tier: "T4",
  tier_rule: "default",
  status: "unavailable",
  reason: "js_required",
  snapshot_id: null,
  word_count: null,
  evidence: false,
};
const SETTINGS = {
  fetch_budget: 150,
  fetches_used: 2,
  js_renderer_opt_in: false,
  renderer_key_saved: false,
};

function routes(extra: Record<string, () => unknown> = {}) {
  return {
    ...signedIn,
    [`GET ${base}/sources`]: () => ({ json: [SOURCE, SPA] }),
    [`GET ${base}/retrieval`]: () => ({ json: SETTINGS }),
    ...extra,
  };
}

beforeEach(() => {
  document.cookie = "forge_csrf=tok123";
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("SourcesPage", () => {
  it("lists sources with tier, unknown date, status and filters", async () => {
    fakeApi(routes());
    renderApp(`/runs/${RUN}/sources`);
    expect(await screen.findByRole("heading", { name: "Sources" })).toBeInTheDocument();
    const [first, second] = await screen.findAllByTestId("source-row");
    if (!first || !second) throw new Error("expected two rows");
    expect(within(first).getByText("T1")).toHaveAttribute(
      "title",
      expect.stringContaining("rule: exact:docs.python.org"),
    );
    expect(within(first).getByText("unknown")).toBeInTheDocument();
    expect(within(second).getByText(/unavailable – needs JavaScript/)).toBeInTheDocument();
    expect(screen.getByTestId("budget-used")).toHaveTextContent("Pages fetched: 2 of 150");
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "unavailable" } });
    expect(screen.getAllByTestId("source-row")).toHaveLength(1);
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Tier"), { target: { value: "T1" } });
    expect(screen.getAllByTestId("source-row")).toHaveLength(1);
  });

  it("shows snapshot text with paragraph numbers as plain text, never HTML", async () => {
    const evil = '<img src=x onerror="window.__pwned=1"> and <b>bold</b>';
    fakeApi(
      routes({
        [`GET ${base}/snapshots/${SID}`]: () => ({
          json: { id: SID, text: `Intro\n\n${evil}`, word_count: 6, sources: [SOURCE] },
        }),
        [`GET ${base}/snapshots/${SID}/paragraphs`]: () => ({
          json: [
            { snapshot_id: SID, n: 1, text: "Intro", char_start: 0, char_end: 7 },
            { snapshot_id: SID, n: 2, text: evil, char_start: 7, char_end: 7 + evil.length },
          ],
        }),
      }),
    );
    renderApp(`/runs/${RUN}/sources`);
    const [row] = await screen.findAllByTestId("source-row");
    if (!row) throw new Error("expected a row");
    fireEvent.click(within(row).getByRole("button", { name: "View text of Python docs" }));
    const panel = await screen.findByTestId("snapshot-panel");
    expect(within(panel).getByText("p1")).toBeInTheDocument();
    expect(within(panel).getByText("p2")).toBeInTheDocument();
    expect(within(panel).getByText(evil)).toBeInTheDocument(); // shown literally
    expect(panel.querySelector("img")).toBeNull();
    expect(panel.querySelector("b")).toBeNull();
    expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined();
    fireEvent.click(within(panel).getByRole("button", { name: "Close text" }));
    expect(screen.queryByTestId("snapshot-panel")).not.toBeInTheDocument();
  });

  it("search console shows provider, rank, snippet and the fallback warning", async () => {
    const { calls } = fakeApi(
      routes({
        "POST /api/v1/search": () => ({
          json: {
            provider: "mock-brave",
            warnings: ["mock: server_error"],
            attempts: [],
            results: [
              {
                url: "https://brave.example.org/a",
                title: "A result",
                snippet: "About invoices",
                provider: "mock-brave",
                rank: 1,
                published_at: null,
              },
            ],
          },
        }),
        [`POST ${base}/sources`]: () => ({
          json: [
            {
              url: "https://brave.example.org/a",
              status: "ok",
              reason: null,
              message: "",
              source_id: "s9",
              snapshot_id: SID,
              cached: false,
            },
          ],
        }),
      }),
    );
    renderApp(`/runs/${RUN}/sources`);
    fireEvent.change(await screen.findByLabelText("Search query"), {
      target: { value: "provider down invoices" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByTestId("search-warning")).toHaveTextContent(
      "Fell back from mock: server_error",
    );
    expect(screen.getByTestId("search-provider")).toHaveTextContent("1 results from mock-brave");
    const result = screen.getByTestId("search-result");
    expect(within(result).getByText("#1")).toBeInTheDocument();
    expect(within(result).getByText("About invoices")).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST" && c.path === "/api/v1/search");
    expect(post?.body).toEqual({ query: "provider down invoices", n: 10, run_id: RUN });
    expect(post?.headers.get("X-CSRF-Token")).toBe("tok123");
    fireEvent.click(within(result).getByRole("button", { name: /Fetch into run/ }));
    await waitFor(() => {
      expect(calls.some((c) => c.method === "POST" && c.path === `${base}/sources`)).toBe(true);
    });
  });

  it("fetches pasted URLs, limits to five and shows reasons", async () => {
    const { calls } = fakeApi(
      routes({
        [`POST ${base}/sources`]: () => ({
          json: [
            {
              url: "https://ok.example/private/a",
              status: "refused",
              reason: "robots",
              message: "",
              source_id: null,
              snapshot_id: null,
              cached: false,
            },
          ],
        }),
      }),
    );
    renderApp(`/runs/${RUN}/sources`);
    const box = await screen.findByLabelText(/Web addresses, one per line/);
    fireEvent.change(box, {
      target: {
        value: Array.from({ length: 6 }, (_, i) => `https://a${String(i)}.example/`).join("\n"),
      },
    });
    expect(screen.getByRole("alert")).toHaveTextContent("At most 5 addresses");
    expect(screen.getByRole("button", { name: "Fetch pages" })).toBeDisabled();
    fireEvent.change(box, { target: { value: "https://ok.example/private/a" } });
    fireEvent.click(screen.getByRole("button", { name: "Fetch pages" }));
    expect(await screen.findByTestId("fetch-results")).toHaveTextContent(
      "refused – the site's robots.txt does not allow it",
    );
    const post = calls.find((c) => c.method === "POST" && c.path === `${base}/sources`);
    expect(post?.body).toEqual({ urls: ["https://ok.example/private/a"] });
  });

  it("saves the budget and the renderer opt-in, and explains a missing key", async () => {
    const { calls } = fakeApi(
      routes({
        [`PATCH ${base}/retrieval`]: () => ({ json: { ...SETTINGS, fetch_budget: 20 } }),
      }),
    );
    renderApp(`/runs/${RUN}/sources`);
    expect(await screen.findByText(/No renderer key is saved/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Fetch budget (pages)"), { target: { value: "20" } });
    fireEvent.click(screen.getByRole("button", { name: "Save budget" }));
    await waitFor(() => {
      expect(screen.getByTestId("budget-used")).toHaveTextContent("of 20");
    });
    fireEvent.click(screen.getByLabelText("Read JavaScript-only pages with a renderer"));
    await waitFor(() => {
      expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toEqual([
        { fetch_budget: 20 },
        { js_renderer_opt_in: true },
      ]);
    });
  });

  it("shows not found for someone else's run", async () => {
    fakeApi({ ...signedIn, [`GET ${base}/sources`]: () => ({ status: 404, json: {} }) });
    renderApp(`/runs/${RUN}/sources`);
    expect(await screen.findByRole("alert")).toHaveTextContent("Run not found.");
  });
});
