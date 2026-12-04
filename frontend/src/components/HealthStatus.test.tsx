import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { HealthStatus } from "@/components/HealthStatus";

function renderWithClient() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <HealthStatus />
    </QueryClientProvider>,
  );
}

function mockFetch(routes: Record<string, { status: number; body: unknown }>) {
  const fetchMock = vi.fn((request: Request) => {
    const path = new URL(request.url).pathname;
    const route = new Map(Object.entries(routes)).get(path) ?? {
      status: 404,
      body: { title: "Not found" },
    };
    return Promise.resolve(
      new Response(JSON.stringify(route.body), {
        status: route.status,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("HealthStatus", () => {
  it("shows checking while loading", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise(() => undefined)),
    );
    renderWithClient();
    expect(screen.getByRole("status")).toHaveTextContent("Backend: checking…");
  });

  it("shows healthy and the version when the backend is ready", async () => {
    const fetchMock = mockFetch({
      "/api/v1/health/ready": { status: 200, body: { status: "ok", database: "ok" } },
      "/api/v1/version": { status: 200, body: { version: "0.0.1", git_sha: "abc123" } },
    });
    renderWithClient();
    expect(await screen.findByText("healthy")).toBeInTheDocument();
    expect(await screen.findByText("Version 0.0.1 (abc123)")).toBeInTheDocument();
    const sent = fetchMock.mock.calls[0]![0];
    expect(sent.headers.get("X-Request-ID")).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("shows unavailable when the backend reports 503", async () => {
    mockFetch({
      "/api/v1/health/ready": {
        status: 503,
        body: { status: "unavailable", database: "unavailable" },
      },
    });
    renderWithClient();
    expect(await screen.findByText("unavailable")).toBeInTheDocument();
  });

  it("shows unavailable when the network fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))),
    );
    renderWithClient();
    expect(await screen.findByText("unavailable")).toBeInTheDocument();
  });
});
