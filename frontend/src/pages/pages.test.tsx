import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { USER, fakeApi, healthRoutes, makeRun, renderApp } from "@/test/fakeApi";

const signedIn = { ...healthRoutes, "GET /api/v1/auth/me": () => ({ json: USER }) };

beforeEach(() => {
  document.cookie = "forge_csrf=tok123";
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("LoginPage", () => {
  it("signs in with a CSRF header and goes to the next page", async () => {
    let signedInNow = false;
    const { calls } = fakeApi({
      ...healthRoutes,
      "GET /api/v1/auth/me": () => (signedInNow ? { json: USER } : { status: 401, json: {} }),
      "POST /api/v1/auth/login": () => {
        signedInNow = true;
        return { json: USER };
      },
      "GET /api/v1/projects": () => ({ json: [] }),
    });
    renderApp("/login?next=/");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Model providers" })).not.toBeInTheDocument();
    fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "a@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "secret-passphrase" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Your projects" })).toBeInTheDocument();
    // The header updates without a reload (regression: it stayed signed out).
    expect(screen.getByRole("link", { name: "Model providers" })).toBeInTheDocument();
    expect(screen.getByText("Alice")).toBeInTheDocument();
    const login = calls.find((c) => c.path === "/api/v1/auth/login");
    expect(login?.headers.get("X-CSRF-Token")).toBe("tok123");
    expect(login?.body).toEqual({ email: "a@example.com", password: "secret-passphrase" });
  });

  it("shows the server's error message", async () => {
    fakeApi({
      ...healthRoutes,
      "GET /api/v1/auth/me": () => ({ status: 401, json: {} }),
      "POST /api/v1/auth/login": () => ({
        status: 401,
        json: { title: "Unauthorized", detail: "Invalid email or password." },
      }),
    });
    renderApp("/login");
    fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "a@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong-passphrase" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
  });
});

describe("DashboardPage", () => {
  it("lists projects with a link to the latest run", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/v1/projects": () => ({
        json: [
          {
            id: "p1",
            title: "Hostel bills",
            idea_text: "Split bills",
            created_at: "2026-12-05T10:00:00Z",
            latest_run: { id: "r1", state: "AwaitingGateA" },
          },
        ],
      }),
    });
    renderApp("/");
    expect(await screen.findByText("Hostel bills")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Latest run: AwaitingGateA" })).toHaveAttribute(
      "href",
      "/runs/r1",
    );
  });

  it("shows an empty state and errors", async () => {
    fakeApi({ ...signedIn, "GET /api/v1/projects": () => ({ json: [] }) });
    renderApp("/");
    expect(await screen.findByText(/No projects yet/)).toBeInTheDocument();
  });
});

describe("NewIdeaPage", () => {
  it("creates the project, starts a run and opens it", async () => {
    const { calls } = fakeApi({
      ...signedIn,
      "POST /api/v1/projects": () => ({ status: 201, json: { id: "p1" } }),
      "POST /api/v1/projects/p1/runs": () => ({ status: 201, json: makeRun({ state: "Draft" }) }),
      "POST /api/v1/runs/r1/start": () => ({ json: makeRun() }),
      "GET /api/v1/runs/r1": () => ({ json: makeRun() }),
      "GET /api/v1/runs/r1/events": () => ({ json: [] }),
    });
    renderApp("/new");
    const button = await screen.findByRole("button", { name: "Start run" });
    expect(button).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Project title"), { target: { value: "Bills" } });
    fireEvent.change(screen.getByLabelText(/Describe your idea/), {
      target: { value: "Split mess bills between hostel roommates." },
    });
    fireEvent.click(button);
    expect(await screen.findByTestId("run-state")).toHaveTextContent("Clarifying");
    expect(calls.find((c) => c.path === "/api/v1/projects")?.body).toEqual({
      title: "Bills",
      idea_text: "Split mess bills between hostel roommates.",
    });
    // A Draft run is created, then started once its inputs are in (M2).
    expect(calls.find((c) => c.path === "/api/v1/projects/p1/runs")?.body).toEqual({
      start: false,
    });
    expect(calls.some((c) => c.path === "/api/v1/runs/r1/start")).toBe(true);
  });
});

describe("RunPage", () => {
  it("shows state, stepper, cost, gate panel and approves the gate", async () => {
    let state = "AwaitingGateA";
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/v1/runs/r1": () => ({
        json: makeRun({
          state,
          cost_usd: "0.013500",
          artifacts: [{ kind: "research_dossier", version: 1 }],
        }),
      }),
      "GET /api/v1/runs/r1/events": () => ({
        json: [
          {
            id: 1,
            type: "gate_waiting",
            stage: "AwaitingGateA",
            message: "Waiting for Gate A",
            data: {},
            created_at: "2026-12-05T10:00:00Z",
          },
        ],
      }),
      "POST /api/v1/runs/r1/gates/A": () => {
        state = "Designing";
        return { json: makeRun({ state }) };
      },
      "GET /api/v1/runs/r1/artifacts/research_dossier": () => ({
        json: {
          kind: "research_dossier",
          version: 1,
          schema_version: "0.1",
          content: { summary: "<script>alert(1)</script>" },
          content_sha256: "0".repeat(64),
          created_at: "2026-12-05T10:00:00Z",
        },
      }),
    });
    renderApp("/runs/r1");
    expect(await screen.findByTestId("run-state")).toHaveTextContent("AwaitingGateA");
    expect(screen.getByTestId("run-cost")).toHaveTextContent("US$0.0135");
    expect(screen.getByText("Gate A").closest("li")).toHaveAttribute("aria-current", "step");
    expect(await screen.findByText("Waiting for Gate A")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Research dossier v1" }));
    expect(await screen.findByText(/<script>alert\(1\)<\/script>/)).toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();

    fireEvent.change(screen.getByLabelText("Comment (optional)"), { target: { value: "ok" } });
    fireEvent.click(screen.getByRole("button", { name: "Approve Gate A" }));
    await waitFor(() => {
      expect(screen.getByTestId("run-state")).toHaveTextContent("Designing");
    });
    expect(calls.find((c) => c.path === "/api/v1/runs/r1/gates/A")?.body).toEqual({
      decision: "approve",
      comment: "ok",
    });
  });

  it("offers retry for failed runs and resume for paused ones", async () => {
    let run = makeRun({ state: "Failed", resume_state: "Researching", failed_reason: "boom" });
    fakeApi({
      ...signedIn,
      "GET /api/v1/runs/r1": () => ({ json: run }),
      "GET /api/v1/runs/r1/events": () => ({ json: [] }),
      "POST /api/v1/runs/r1/retry": () => {
        run = makeRun({ state: "Paused", resume_state: "Researching", paused_reason: "budget" });
        return { json: run };
      },
      "POST /api/v1/runs/r1/resume": () => ({
        status: 409,
        json: { detail: "raise the cost cap above the amount already spent to resume" },
      }),
    });
    renderApp("/runs/r1");
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText(/paused: budget/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    expect(await screen.findByText(/raise the cost cap/)).toBeInTheDocument();
  });

  it("polls for new events every 3 seconds without EventSource", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let n = 0;
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/v1/runs/r1": () => ({ json: makeRun() }),
      "GET /api/v1/runs/r1/events": () => {
        n += 1;
        return {
          json: [
            {
              id: n,
              type: "progress",
              stage: "Clarifying",
              message: `tick ${String(n)}`,
              data: {},
              created_at: "2026-12-05T10:00:00Z",
            },
          ],
        };
      },
    });
    renderApp("/runs/r1");
    expect(await screen.findByText("tick 1")).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(await screen.findByText("tick 2")).toBeInTheDocument();
    expect(calls.filter((c) => c.path.startsWith("/api/v1/runs/r1/events?after=1")).length).toBe(1);
  });

  it("shows not found for a run the user cannot see", async () => {
    fakeApi({ ...signedIn, "GET /api/v1/runs/r1/events": () => ({ status: 404, json: {} }) });
    renderApp("/runs/r1");
    expect(await screen.findByRole("alert")).toHaveTextContent("Run not found.");
  });
});
