import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useRunEvents } from "@/hooks/useRunEvents";

type Listener = (e: Event) => void;

class FakeEventSource {
  static last: FakeEventSource | undefined;
  listeners = new Map<string, Listener[]>();
  closed = false;
  url: string;
  constructor(url: string) {
    this.url = url;
    FakeEventSource.last = this;
  }
  addEventListener(type: string, fn: Listener) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn]);
  }
  emit(type: string, data?: unknown) {
    const event =
      data === undefined ? new Event(type) : new MessageEvent(type, { data: JSON.stringify(data) });
    for (const fn of this.listeners.get(type) ?? []) fn(event);
  }
  close() {
    this.closed = true;
  }
}

const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>
);
const ev = (id: number, type = "stage_started") => ({
  id,
  type,
  stage: "Clarifying",
  message: "m",
  data: {},
  created_at: "2026-12-05T10:00:00Z",
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("useRunEvents over SSE", () => {
  it("collects events, deduplicates and closes on end", () => {
    vi.stubGlobal("EventSource", FakeEventSource);
    const { result } = renderHook(() => useRunEvents("r1"), { wrapper });
    const source = FakeEventSource.last;
    if (!source) throw new Error("no EventSource");
    expect(source.url).toBe("/api/v1/runs/r1/events/stream");
    act(() => {
      source.emit("open");
      source.emit("run_event", ev(1));
      source.emit("run_event", ev(1));
      source.emit("run_event", ev(2, "progress"));
    });
    expect(result.current.mode).toBe("live");
    expect(result.current.events.map((e) => e.id)).toEqual([1, 2]);
    act(() => {
      source.emit("end");
    });
    expect(source.closed).toBe(true);
    expect(result.current.mode).toBe("closed");
  });

  it("falls back to polling after repeated errors", () => {
    vi.stubGlobal("EventSource", FakeEventSource);
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json([]))),
    );
    const { result } = renderHook(() => useRunEvents("r1"), { wrapper });
    const source = FakeEventSource.last;
    if (!source) throw new Error("no EventSource");
    act(() => {
      source.emit("error");
      source.emit("error");
      source.emit("error");
    });
    expect(source.closed).toBe(true);
    expect(result.current.mode).toBe("polling");
  });
});
