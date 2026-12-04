import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ErrorBoundary } from "@/components/ErrorBoundary";
import { USER, fakeApi, healthRoutes, renderApp } from "@/test/fakeApi";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("App routes", () => {
  it("sends signed-out visitors to the sign-in page", async () => {
    fakeApi({ ...healthRoutes, "GET /api/v1/auth/me": () => ({ status: 401, json: {} }) });
    renderApp("/");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(document.title).toBe("Sign in · FORGE");
  });

  it("renders not found for unknown paths", async () => {
    fakeApi({ ...healthRoutes, "GET /api/v1/auth/me": () => ({ status: 401, json: {} }) });
    renderApp("/nope");
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(document.title).toBe("Not found · FORGE");
  });

  it("shows the user and a sign-out button when signed in", async () => {
    const { calls } = fakeApi({
      ...healthRoutes,
      "GET /api/v1/auth/me": () => ({ json: USER }),
      "GET /api/v1/projects": () => ({ json: [] }),
      "POST /api/v1/auth/logout": () => ({ status: 204 }),
    });
    document.cookie = "forge_csrf=tok123";
    renderApp("/");
    expect(await screen.findByText("Alice")).toBeInTheDocument();
    screen.getByRole("button", { name: "Sign out" }).click();
    await vi.waitFor(() => {
      expect(calls.some((c) => c.method === "POST" && c.path === "/api/v1/auth/logout")).toBe(true);
    });
  });

  it("shows an error when the session check fails", async () => {
    fakeApi({ ...healthRoutes, "GET /api/v1/auth/me": () => ({ status: 500, json: {} }) });
    renderApp("/");
    expect(await screen.findByText(/Could not check your session/)).toBeInTheDocument();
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
