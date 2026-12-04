import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App } from "@/App";
import { ErrorBoundary } from "@/components/ErrorBoundary";

function renderAt(path: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => new Promise(() => undefined)),
  );
  const client = new QueryClient();
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("App routes", () => {
  it("renders the home page with a title", () => {
    renderAt("/");
    expect(screen.getByRole("heading", { level: 1, name: "FORGE" })).toBeInTheDocument();
    expect(document.title).toBe("Home · FORGE");
  });

  it("renders not found for unknown paths", () => {
    renderAt("/nope");
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(document.title).toBe("Not found · FORGE");
  });
});

describe("ErrorBoundary", () => {
  it("shows a friendly message when a child throws", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    function Broken(): never {
      throw new Error("boom");
    }
    render(
      <ErrorBoundary>
        <Broken />
      </ErrorBoundary>,
    );
    expect(screen.getByRole("heading", { name: "Something went wrong" })).toBeInTheDocument();
    spy.mockRestore();
  });
});
