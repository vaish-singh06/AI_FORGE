import { describe, expect, it, vi } from "vitest";

import { mergeEvents } from "@/hooks/useRunEvents";
import { csrfMiddleware, readCookie } from "@/lib/http";
import {
  STAGES,
  artifactLabel,
  formatUsd,
  gateFor,
  isCancellable,
  stageIndex,
  stageStatuses,
  waitsForUser,
} from "@/lib/stages";
import { safeNext } from "@/pages/LoginPage";

const ev = (id: number) => ({
  id,
  type: "progress",
  stage: null,
  message: "",
  data: {},
  created_at: "2026-12-05T10:00:00Z",
});

describe("stages", () => {
  it("marks earlier stages done and the current one current", () => {
    const s = stageStatuses("Designing");
    expect(s.slice(0, 7)).toEqual(Array(7).fill("done"));
    expect(s[7]).toBe("current");
    expect(s.at(-1)).toBe("todo");
  });

  it("uses the resume state for paused and failed runs", () => {
    expect(stageIndex("Paused", "Planning")).toBe(10);
    expect(stageIndex("Paused", "AwaitingAnswers")).toBe(1);
    expect(stageIndex("Failed", "Clarifying")).toBe(0);
  });

  it("marks everything done when delivered", () => {
    expect(stageStatuses("Delivered").every((x) => x === "done")).toBe(true);
    expect(STAGES).toHaveLength(15);
  });

  it("knows gates, cancellability, labels and money", () => {
    expect(gateFor("AwaitingGateB")).toBe("B");
    expect(gateFor("Planning")).toBeNull();
    expect(gateFor("AwaitingAnswers")).toBeNull();
    expect(waitsForUser("AwaitingAnswers")).toBe(true);
    expect(waitsForUser("AwaitingBrief")).toBe(true);
    expect(waitsForUser("Briefing")).toBe(false);
    expect(waitsForUser("AwaitingGateA")).toBe(false);
    expect(artifactLabel("idea_brief")).toBe("Idea brief");
    expect(isCancellable("Paused")).toBe(true);
    expect(isCancellable("Delivered")).toBe(false);
    expect(artifactLabel("implementation_plan")).toBe("Implementation plan");
    expect(artifactLabel("mystery")).toBe("mystery");
    expect(formatUsd("0.013500")).toBe("US$0.0135");
    expect(formatUsd("n/a")).toBe("n/a");
  });
});

describe("mergeEvents", () => {
  it("appends only unseen events in order", () => {
    const merged = mergeEvents([ev(1), ev(2)], [ev(2), ev(4), ev(3)]);
    expect(merged.map((e) => e.id)).toEqual([1, 2, 3, 4]);
  });

  it("returns the same array when nothing is new", () => {
    const current = [ev(1)];
    expect(mergeEvents(current, [ev(1)])).toBe(current);
  });
});

describe("safeNext", () => {
  it("only allows same-site paths", () => {
    expect(safeNext("/runs/1")).toBe("/runs/1");
    expect(safeNext("//evil.example")).toBe("/");
    expect(safeNext("https://evil.example")).toBe("/");
    expect(safeNext(null)).toBe("/");
  });
});

describe("CSRF", () => {
  it("reads cookies", () => {
    expect(readCookie("forge_csrf", "a=1; forge_csrf=x%3Dy; b=2")).toBe("x=y");
    expect(readCookie("missing", "a=1")).toBeNull();
  });

  it("adds the header on unsafe requests and fetches a token when missing", async () => {
    document.cookie = "forge_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
    const fetchMock = vi.fn(() => Promise.resolve(Response.json({ csrf_token: "fresh" })));
    vi.stubGlobal("fetch", fetchMock);
    const onRequest = csrfMiddleware.onRequest;
    if (!onRequest) throw new Error("middleware missing");
    const post = new Request("http://localhost/api/v1/projects", { method: "POST" });
    const out = (await onRequest({ request: post } as never)) as Request;
    expect(out.headers.get("X-CSRF-Token")).toBe("fresh");
    const get = new Request("http://localhost/api/v1/projects");
    const same = (await onRequest({ request: get } as never)) as Request;
    expect(same.headers.get("X-CSRF-Token")).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
  });
});
