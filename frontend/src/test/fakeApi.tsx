import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";

import { App } from "@/App";

export interface Call {
  method: string;
  path: string;
  body: unknown;
  headers: Headers;
}
type Handler = (call: Call) => { status?: number; json?: unknown } | undefined;

function parseBody(text: string): unknown {
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return text; // multipart uploads and other non-JSON bodies
  }
}

/** Stub global fetch with a route table: "METHOD /path" -> handler. Records every call. */
export function fakeApi(table: Record<string, Handler>) {
  const routes = new Map(Object.entries(table));
  const calls: Call[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const url = new URL(request.url);
    const text = request.method === "GET" ? "" : await request.text();
    const call: Call = {
      method: request.method,
      path: url.pathname + url.search,
      body: text ? parseBody(text) : null,
      headers: request.headers,
    };
    calls.push(call);
    const key = `${call.method} ${url.pathname}`;
    const result = routes.get(key)?.(call) ?? { status: 404, json: { title: "Not found" } };
    const status = result.status ?? 200;
    return new Response(status === 204 ? null : JSON.stringify(result.json ?? {}), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock };
}

export function renderApp(path: string, extra?: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
        {extra}
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

export const USER = { id: "u1", email: "a@example.com", display_name: "Alice", is_admin: false };
export const healthRoutes: Record<string, Handler> = {
  "GET /api/v1/health/ready": () => ({ json: { status: "ok", database: "ok" } }),
  "GET /api/v1/version": () => ({ json: { version: "0.0.1", git_sha: "abc" } }),
};

export function makeRun(over: Record<string, unknown> = {}) {
  return {
    id: "r1",
    project_id: "p1",
    state: "Clarifying",
    resume_state: null,
    paused_reason: null,
    failed_reason: null,
    cost_usd: "0.000000",
    cost_cap_usd: "15.000000",
    provider: null,
    model: null,
    created_at: "2026-12-05T10:00:00Z",
    started_at: "2026-12-05T10:00:00Z",
    finished_at: null,
    artifacts: [],
    ...over,
  };
}
