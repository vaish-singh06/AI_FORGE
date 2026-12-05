import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { fileProblem } from "@/components/InputsPanel";
import { dropFromProvenance, marksFor } from "@/pages/BriefPage";
import { USER, fakeApi, healthRoutes, makeRun, renderApp } from "@/test/fakeApi";

const signedIn = { ...healthRoutes, "GET /api/v1/auth/me": () => ({ json: USER }) };

beforeEach(() => {
  document.cookie = "forge_csrf=tok123";
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const question = (i: number) => ({
  id: `Q-${String(i)}`,
  text: `Question ${String(i)}?`,
  decision: `decision ${String(i)}`,
  suggestions: ["Web", "Android"],
  default: "Web",
  allow_free_text: true,
});

const BRIEF = {
  schema_version: "1.0" as const,
  title: "Hostel bills",
  one_liner: "Split the mess bill",
  problem: "Roommates argue about the mess bill.",
  target_users: ["roommates"],
  jobs_to_be_done: [],
  core_features: [
    { name: "Record who paid", description: "", priority: "must" },
    { name: "Reminders", description: "", priority: "should" },
  ],
  non_goals: [],
  constraints: {
    budget: null,
    deadline: null,
    team_skills: [],
    preferred_stack: [],
    platforms: [],
    other: ["Platform: Web"],
  },
  success_metrics: [],
  assumptions: ["Everyone has a phone"],
  open_questions: [],
  size: "S" as const,
  size_reason: "One small app",
  source_material: ["in-1"],
  provenance: [
    { field: "problem", kind: "stated", quote: "mess bill", question_id: null },
    { field: "core_features[1].name", kind: "assumed", quote: null, question_id: null },
    { field: "constraints.other[0]", kind: "default", quote: null, question_id: "Q-1" },
    { field: "assumptions[0]", kind: "assumed", quote: null, question_id: null },
  ],
};

function clarification(answers: unknown[] = [], over: Record<string, unknown> = {}) {
  return {
    version: 1 + answers.length,
    size: "S",
    size_reason: "One small app",
    size_overridden: false,
    draft: BRIEF,
    questions: [question(1), question(2), question(3)],
    answers,
    answered: answers.length,
    total: 3,
    ...over,
  };
}

describe("helpers", () => {
  it("marks default and assumed fields, including children", () => {
    expect(marksFor(BRIEF.provenance as never, "core_features")).toEqual(["assumed"]);
    expect(marksFor(BRIEF.provenance as never, "constraints.other[0]")).toEqual(["default"]);
    expect(marksFor(BRIEF.provenance as never, "problem")).toEqual([]);
  });

  it("drops provenance of a removed item and shifts later ones", () => {
    const out = dropFromProvenance(
      [
        { field: "core_features[0].name", kind: "stated" },
        { field: "core_features[1].name", kind: "assumed" },
        { field: "problem", kind: "stated" },
      ] as never,
      "core_features",
      0,
    );
    expect(out.map((p) => p.field)).toEqual(["core_features[0].name", "problem"]);
    expect(out[0]?.kind).toBe("assumed");
  });

  it("checks file type and size in the browser", () => {
    expect(fileProblem(new File(["x"], "idea.pdf"))).toBeNull();
    expect(fileProblem(new File(["x"], "notes.md"))).toBeNull();
    expect(fileProblem(new File(["x"], "evil.exe"))).toMatch(/only PDF/);
    expect(fileProblem(new File(["x"], "page.html"))).toMatch(/only PDF/);
    expect(fileProblem(new File([], "empty.txt"))).toMatch(/empty/);
    const big = new File(["x"], "big.pdf");
    Object.defineProperty(big, "size", { value: 11 * 1024 * 1024 });
    expect(fileProblem(big)).toMatch(/10 MB/);
  });
});

describe("ClarifyPage", () => {
  it("autosaves answers, shows progress and skips the rest with defaults", async () => {
    let saved: unknown[] = [];
    let state = "AwaitingAnswers";
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/v1/runs/r1": () => ({ json: makeRun({ state }) }),
      "GET /api/v1/runs/r1/clarification": () => ({ json: clarification(saved) }),
      "PUT /api/v1/runs/r1/answers": (c) => {
        saved = (c.body as { answers: unknown[] }).answers;
        return { json: clarification(saved) };
      },
      "POST /api/v1/runs/r1/answers/submit": () => {
        state = "Briefing";
        return { json: makeRun({ state }) };
      },
      "GET /api/v1/runs/r1/events": () => ({ json: [] }),
    });
    renderApp("/runs/r1/clarify");
    expect(await screen.findByText("Question 1?")).toBeInTheDocument();
    expect(screen.getByText("Affects: decision 1")).toBeInTheDocument();
    expect(screen.getByTestId("size-badge")).toHaveTextContent("S");
    expect(screen.getByTestId("progress")).toHaveTextContent("0 of 3 answered");
    expect(screen.getByRole("button", { name: "Submit answers" })).toBeDisabled();

    const chips = screen.getByRole("group", { name: "Suggestions for Q-1" });
    fireEvent.click(chips.querySelectorAll("button")[1] as HTMLElement); // "Android"
    fireEvent.change(screen.getByLabelText("Or write your own answer", { selector: "#Q-2-text" }), {
      target: { value: "Weekends only" },
    });
    expect(screen.getByTestId("progress")).toHaveTextContent("2 of 3 answered");
    await waitFor(
      () => {
        expect(calls.some((c) => c.method === "PUT")).toBe(true);
      },
      { timeout: 3000 },
    );
    expect(saved).toEqual([
      { question_id: "Q-1", source: "choice", value: "Android" },
      { question_id: "Q-2", source: "text", value: "Weekends only" },
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Skip the rest, use defaults" }));
    expect(await screen.findByTestId("run-state")).toHaveTextContent("Briefing");
    const submit = calls.find((c) => c.path.endsWith("/answers/submit"));
    expect(submit?.body).toMatchObject({ skip_rest: true, confirm: false });
    expect(submit?.headers.get("X-CSRF-Token")).toBe("tok123");
  });

  it("skip all confirms the brief in one click (AC-M2.8)", async () => {
    let state = "AwaitingAnswers";
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/v1/runs/r1": () => ({ json: makeRun({ state }) }),
      "GET /api/v1/runs/r1/clarification": () => ({ json: clarification([]) }),
      "POST /api/v1/runs/r1/answers/submit": () => {
        state = "Briefing";
        return { json: makeRun({ state }) };
      },
      "GET /api/v1/runs/r1/events": () => ({ json: [] }),
    });
    renderApp("/runs/r1/clarify");
    const skip = await screen.findByRole("button", { name: "Skip all, use defaults" });
    expect(skip).toHaveAccessibleDescription(/confirms the brief/);
    fireEvent.click(skip);
    expect(await screen.findByTestId("run-state")).toHaveTextContent("Briefing");
    const submit = calls.find((c) => c.path.endsWith("/answers/submit"));
    expect(submit?.body).toMatchObject({ answers: [], skip_rest: true, confirm: true });
  });

  it("changes the size, which asks new questions", async () => {
    let state = "AwaitingAnswers";
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/v1/runs/r1": () => ({ json: makeRun({ state }) }),
      "GET /api/v1/runs/r1/clarification": () => ({ json: clarification() }),
      "POST /api/v1/runs/r1/size": () => {
        state = "Clarifying";
        return { json: makeRun({ state }) };
      },
      "GET /api/v1/runs/r1/events": () => ({ json: [] }),
    });
    renderApp("/runs/r1/clarify");
    fireEvent.change(await screen.findByLabelText(/Change the size/), { target: { value: "M" } });
    expect(await screen.findByTestId("run-state")).toHaveTextContent("Clarifying");
    expect(calls.find((c) => c.path.endsWith("/size"))?.body).toEqual({ size: "M" });
  });

  it("explains when the run is not waiting for answers", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/v1/runs/r1": () => ({ json: makeRun({ state: "Researching" }) }),
    });
    renderApp("/runs/r1/clarify");
    expect(await screen.findByText(/not waiting for answers/)).toBeInTheDocument();
  });
});

describe("BriefPage", () => {
  const routes = (initial: string, onEdit?: (b: unknown) => void) => {
    let state = initial;
    let version = 1;
    let brief: unknown = BRIEF;
    return {
      ...signedIn,
      "GET /api/v1/runs/r1": () => ({ json: makeRun({ state }) }),
      "GET /api/v1/runs/r1/events": () => ({ json: [] }),
      "GET /api/v1/runs/r1/brief": () => ({
        json: {
          version,
          brief,
          versions: Array.from({ length: version }, (_, i) => ({
            version: i + 1,
            created_at: "2026-12-05T10:00:00Z",
          })),
        },
      }),
      "PUT /api/v1/runs/r1/brief": (c: { body: unknown }) => {
        brief = (c.body as { brief: unknown }).brief;
        onEdit?.(brief);
        version += 1;
        return {
          json: {
            version,
            brief,
            versions: [1, 2].map((v) => ({ version: v, created_at: "2026-12-05T10:00:00Z" })),
          },
        };
      },
      "POST /api/v1/runs/r1/brief/confirm": () => {
        state = "Researching";
        return { json: makeRun({ state }) };
      },
      "GET /api/v1/runs/r1/artifacts/idea_brief": () => ({
        json: { kind: "idea_brief", version: 1, schema_version: "1.0", content: BRIEF },
      }),
    };
  };

  it("edits the brief (remove a feature, add a non-goal), saves it and confirms", async () => {
    let edited: Record<string, unknown> = {};
    const { calls } = fakeApi(routes("AwaitingBrief", (b) => (edited = b as never)));
    renderApp("/runs/r1/brief");
    expect(await screen.findByLabelText("Problem")).toHaveValue(BRIEF.problem);
    // Default and assumed values are marked.
    expect(screen.getAllByText("assumed").length).toBeGreaterThan(0);
    expect(screen.getAllByText("default answer").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Remove feature 2" }));
    fireEvent.change(screen.getByLabelText("New non-goals"), { target: { value: "No payments" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Add" })[1]!);
    fireEvent.click(screen.getByRole("button", { name: "Confirm brief" }));
    expect(await screen.findByTestId("run-state")).toHaveTextContent("Researching");
    expect(edited["non_goals"]).toEqual(["No payments"]);
    expect((edited["core_features"] as unknown[]).length).toBe(1);
    // The removed feature's provenance went with it.
    expect(JSON.stringify(edited["provenance"])).not.toContain("core_features[1]");
    const order = calls.filter((c) => c.method !== "GET").map((c) => c.path);
    expect(order).toEqual(["/api/v1/runs/r1/brief", "/api/v1/runs/r1/brief/confirm"]);
  });

  it("after confirmation saves a new version and shows the history", async () => {
    fakeApi(routes("Researching"));
    renderApp("/runs/r1/brief");
    fireEvent.change(await screen.findByLabelText("Title"), {
      target: { value: "Hostel bills v2" },
    });
    expect(screen.queryByRole("button", { name: "Confirm brief" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Saved as v2.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "v1" }));
    expect(await screen.findByText(/Viewing v1/)).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByLabelText("Title")).toHaveValue("Hostel bills");
    });
    expect(screen.getByLabelText("Title")).toHaveAttribute("readonly");
  });

  it("renders model text as text, never as HTML", async () => {
    const evil = { ...BRIEF, problem: '<img src=x onerror="alert(1)">' };
    fakeApi({
      ...routes("AwaitingBrief"),
      "GET /api/v1/runs/r1/brief": () => ({
        json: {
          version: 1,
          brief: evil,
          versions: [{ version: 1, created_at: "2026-12-05T10:00:00Z" }],
        },
      }),
    });
    renderApp("/runs/r1/brief");
    expect(await screen.findByLabelText("Problem")).toHaveValue(evil.problem);
    expect(document.querySelector("img")).toBeNull();
  });
});

describe("RunPage waiting states and Draft inputs", () => {
  it("links to the questions and the brief", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/v1/runs/r1": () => ({ json: makeRun({ state: "AwaitingAnswers" }) }),
      "GET /api/v1/runs/r1/events": () => ({ json: [] }),
    });
    renderApp("/runs/r1");
    expect(await screen.findByRole("link", { name: "Answer the questions" })).toHaveAttribute(
      "href",
      "/runs/r1/clarify",
    );
  });

  it("lists Draft inputs, refuses bad files in the browser and starts", async () => {
    const inputs = {
      inputs: [
        {
          id: "i1",
          kind: "text",
          name: "Idea description",
          url: null,
          media_type: null,
          size_bytes: 40,
          status: "ready",
          preview: "Split bills",
          tokens: 10,
          included_tokens: 10,
          truncated: false,
        },
        {
          id: "i2",
          kind: "link",
          name: "Long page",
          url: "https://e.example/",
          media_type: "text/html",
          size_bytes: 9000,
          status: "ready",
          preview: "Long page text",
          tokens: 40000,
          included_tokens: 29990,
          truncated: true,
        },
      ],
      budget: { limit_tokens: 30000, used_tokens: 30000, cut: [] },
    };
    let state = "Draft";
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/v1/runs/r1": () => ({ json: makeRun({ state }) }),
      "GET /api/v1/runs/r1/events": () => ({ json: [] }),
      "GET /api/v1/runs/r1/inputs": () => ({ json: inputs }),
      "POST /api/v1/runs/r1/start": () => {
        state = "Clarifying";
        return { json: makeRun({ state }) };
      },
    });
    renderApp("/runs/r1");
    expect(await screen.findAllByTestId("input-row")).toHaveLength(2);
    expect(screen.getByText(/shortened to fit \(29990 of 40000 tokens\)/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove Idea description" })).toBeNull();
    const picker = screen.getByLabelText("Add a file");
    await act(async () => {
      fireEvent.change(picker, { target: { files: [new File(["MZ"], "tool.exe")] } });
      await Promise.resolve();
    });
    expect(await screen.findByText(/tool.exe: only PDF/)).toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("/inputs/files"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Start run" }));
    await waitFor(() => {
      expect(screen.getByTestId("run-state")).toHaveTextContent("Clarifying");
    });
  });
});

describe("NewIdeaPage inputs", () => {
  it("adds links and files to the Draft, and shows refusals instead of starting", async () => {
    let state = "Draft";
    const inputs = { inputs: [], budget: { limit_tokens: 30000, used_tokens: 0, cut: [] } };
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/v1/credentials": () => ({ json: [] }),
      "POST /api/v1/projects": () => ({ status: 201, json: { id: "p1" } }),
      "POST /api/v1/projects/p1/runs": () => ({ status: 201, json: makeRun({ state }) }),
      "POST /api/v1/runs/r1/inputs/links": () => ({
        status: 422,
        json: { title: "Request error", detail: "That address is not allowed." },
      }),
      "POST /api/v1/runs/r1/inputs/files": () => ({ status: 201, json: inputs }),
      "POST /api/v1/runs/r1/start": () => {
        state = "Clarifying";
        return { json: makeRun({ state }) };
      },
      "GET /api/v1/runs/r1": () => ({ json: makeRun({ state }) }),
      "GET /api/v1/runs/r1/events": () => ({ json: [] }),
      "GET /api/v1/runs/r1/inputs": () => ({ json: inputs }),
    });
    renderApp("/new");
    fireEvent.change(await screen.findByLabelText("Project title"), { target: { value: "Bills" } });
    fireEvent.change(screen.getByLabelText(/Describe your idea/), {
      target: { value: "Split mess bills between hostel roommates." },
    });
    const addLink = screen.getByRole("button", { name: "Add link" });
    fireEvent.change(screen.getByLabelText("Web page address"), { target: { value: "ftp://x" } });
    expect(addLink).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Web page address"), {
      target: { value: "http://169.254.169.254/" },
    });
    fireEvent.click(addLink);
    expect(screen.getByText("http://169.254.169.254/")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/^Files/), {
      target: { files: [new File(["%PDF-1.4"], "idea.pdf"), new File(["MZ"], "x.exe")] },
    });
    expect(await screen.findByText(/x.exe: only PDF/)).toBeInTheDocument();
    expect(screen.getByText("idea.pdf")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Start run" }));
    // The link was refused: the run stays a Draft and the reason is shown on the run page.
    expect(await screen.findByText(/That address is not allowed/)).toBeInTheDocument();
    expect(screen.getByTestId("run-state")).toHaveTextContent("Draft");
    expect(calls.some((c) => c.path.endsWith("/inputs/files"))).toBe(true);
    expect(calls.some((c) => c.path.endsWith("/start"))).toBe(false);
  });
});
