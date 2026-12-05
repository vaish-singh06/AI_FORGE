import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { USER, fakeApi, healthRoutes, makeRun, renderApp } from "@/test/fakeApi";

const signedIn = { ...healthRoutes, "GET /api/v1/auth/me": () => ({ json: USER }) };
const PROVIDERS = [
  {
    id: "xai",
    name: "xAI (Grok)",
    needs_key: true,
    custom_url: false,
    default_base_url: "https://api.x.ai/v1",
    local: false,
  },
  {
    id: "ollama",
    name: "Ollama (local)",
    needs_key: false,
    custom_url: true,
    default_base_url: "http://localhost:11434/v1",
    local: true,
  },
];
const GROK = {
  id: "c1",
  provider: "xai",
  provider_name: "xAI (Grok)",
  label: "my grok",
  base_url: null,
  key_hint: "1234",
  status: "valid",
  validated_at: "2026-12-05T10:00:00Z",
  models: [
    { id: "grok-a", name: "grok-a", price_input_per_mtok: null, price_output_per_mtok: null },
    { id: "grok-b", name: "grok-b", price_input_per_mtok: "1", price_output_per_mtok: "2" },
  ],
};

beforeEach(() => {
  document.cookie = "forge_csrf=tok123";
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ProvidersPage", () => {
  it("adds a key, clears the key field and shows the models", async () => {
    let saved = false;
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/v1/providers": () => ({ json: PROVIDERS }),
      "GET /api/v1/credentials": () => ({ json: saved ? [GROK] : [] }),
      "POST /api/v1/credentials": () => {
        saved = true;
        return { status: 201, json: GROK };
      },
    });
    renderApp("/settings/providers");
    expect(await screen.findByText("No keys yet.")).toBeInTheDocument();
    await screen.findByRole("option", { name: "xAI (Grok)" });
    fireEvent.change(screen.getByLabelText("Provider"), { target: { value: "xai" } });
    expect(screen.queryByLabelText("Base URL")).not.toBeInTheDocument(); // fixed address
    const key = screen.getByLabelText("API key");
    expect(key).toHaveAttribute("type", "password");
    expect(key).toHaveAttribute("autocomplete", "off");
    fireEvent.change(key, { target: { value: "xai-secret" } });
    fireEvent.click(screen.getByRole("button", { name: "Check and save key" }));
    expect(await screen.findByText(/2 models available/)).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST" && c.path === "/api/v1/credentials");
    expect(post?.body).toEqual({
      provider: "xai",
      label: "xAI (Grok)",
      api_key: "xai-secret",
      base_url: null,
    });
    expect(post?.headers.get("X-CSRF-Token")).toBe("tok123");
    expect(screen.getByLabelText("API key")).toHaveValue("");
    const row = (await screen.findByText("my grok")).closest("li");
    expect(row).not.toBeNull();
    expect(within(row as HTMLElement).getByText(/key …1234/)).toBeInTheDocument();
    expect(within(row as HTMLElement).getByText("Valid")).toBeInTheDocument();
  });

  it("asks for a base URL for local providers and shows server errors", async () => {
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/v1/providers": () => ({ json: PROVIDERS }),
      "GET /api/v1/credentials": () => ({ json: [] }),
      "POST /api/v1/credentials": () => ({
        status: 422,
        json: { detail: "Could not validate the key: timeout" },
      }),
    });
    renderApp("/settings/providers");
    await screen.findByRole("option", { name: "Ollama (local)" });
    fireEvent.change(screen.getByLabelText("Provider"), { target: { value: "ollama" } });
    expect(screen.getByLabelText("Base URL")).toHaveValue("http://localhost:11434/v1");
    expect(screen.getByLabelText("API key (optional)")).not.toBeRequired();
    fireEvent.click(screen.getByRole("button", { name: "Check and save key" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("timeout");
    const post = calls.find((c) => c.method === "POST" && c.path === "/api/v1/credentials");
    expect(post?.body).toMatchObject({
      provider: "ollama",
      api_key: null,
      base_url: "http://localhost:11434/v1",
    });
  });

  it("rechecks and deletes a key", async () => {
    let creds = [GROK];
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/v1/providers": () => ({ json: PROVIDERS }),
      "GET /api/v1/credentials": () => ({ json: creds }),
      "POST /api/v1/credentials/c1/refresh": () => ({
        status: 422,
        json: { detail: "The provider rejected this API key." },
      }),
      "DELETE /api/v1/credentials/c1": () => {
        creds = [];
        return { status: 204 };
      },
    });
    vi.stubGlobal("confirm", () => true);
    renderApp("/settings/providers");
    fireEvent.click(await screen.findByRole("button", { name: "Recheck my grok" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("rejected");
    fireEvent.click(screen.getByRole("button", { name: "Delete my grok" }));
    expect(await screen.findByText("No keys yet.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "DELETE")).toBe(true);
  });
});

describe("NewIdeaPage model choice", () => {
  const routes = (onRun: (body: unknown) => void) => ({
    ...signedIn,
    "GET /api/v1/credentials": () => ({ json: [GROK] }),
    "POST /api/v1/projects": () => ({ status: 201, json: { id: "p1" } }),
    "POST /api/v1/projects/p1/runs": (c: { body: unknown }) => {
      onRun(c.body);
      return { status: 201, json: makeRun({ provider: "xai", model: "grok-a" }) };
    },
    "POST /api/v1/runs/r1/start": () => ({ json: makeRun({ provider: "xai", model: "grok-a" }) }),
    "GET /api/v1/runs/r1": () => ({ json: makeRun({ provider: "xai", model: "grok-a" }) }),
    "GET /api/v1/runs/r1/events": () => ({ json: [] }),
  });

  const fillIdea = async () => {
    fireEvent.change(await screen.findByLabelText("Project title"), { target: { value: "Bills" } });
    fireEvent.change(screen.getByLabelText(/Describe your idea/), {
      target: { value: "Split mess bills between hostel roommates." },
    });
  };

  it("sends the chosen model with the user's prices when the price is unknown", async () => {
    let body: unknown;
    fakeApi(routes((b) => (body = b)));
    renderApp("/new");
    await fillIdea();
    expect(await screen.findByLabelText("Model")).toHaveValue("grok-a");
    fireEvent.change(screen.getByLabelText("Input price"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("Output price"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Start run" }));
    expect(await screen.findByTestId("run-model")).toHaveTextContent("grok-a (xai)");
    expect(body).toEqual({
      credential_id: "c1",
      model: "grok-a",
      price_input_per_mtok: "2",
      price_output_per_mtok: "10",
      start: false,
    });
  });

  it("needs no price for a known model, and can run without a model", async () => {
    const bodies: unknown[] = [];
    fakeApi(routes((b) => bodies.push(b)));
    renderApp("/new");
    await fillIdea();
    fireEvent.change(await screen.findByLabelText("Model"), { target: { value: "grok-b" } });
    expect(screen.queryByLabelText("Input price")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Provider key"), { target: { value: "" } });
    expect(screen.queryByLabelText("Model")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Start run" }));
    await waitFor(() => {
      expect(bodies).toEqual([{ start: false }]);
    });
  });

  it("links to the providers page when the user has no keys", async () => {
    fakeApi({ ...signedIn, "GET /api/v1/credentials": () => ({ json: [] }) });
    renderApp("/new");
    expect(await screen.findByRole("link", { name: "Add a key" })).toHaveAttribute(
      "href",
      "/settings/providers",
    );
  });
});

describe("Search providers (M3)", () => {
  const SEARCH = [
    { id: "tavily", name: "Tavily", kind: "search", needs_key: true, price_per_call_usd: "0.008" },
    {
      id: "mock",
      name: "Mock search A",
      kind: "search",
      needs_key: false,
      price_per_call_usd: "0",
    },
  ];
  const key = (id: string, label: string, position: number) => ({
    id,
    provider: "tavily",
    provider_name: "Tavily",
    kind: "search",
    label,
    key_hint: "cdef",
    status: "valid",
    validated_at: "2026-12-05T10:00:00Z",
    position,
  });

  it("adds a search key, clears the field and shows the fallback order", async () => {
    let keys: ReturnType<typeof key>[] = [key("s1", "First", 1)];
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/v1/providers": () => ({ json: PROVIDERS }),
      "GET /api/v1/credentials": () => ({ json: [] }),
      "GET /api/v1/search/providers": () => ({ json: SEARCH }),
      "GET /api/v1/search/credentials": () => ({ json: keys }),
      "POST /api/v1/search/credentials": () => {
        keys = [...keys, key("s2", "Second", 2)];
        return { status: 201, json: keys[1] };
      },
    });
    renderApp("/settings/providers");
    expect(await screen.findByText("Primary")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Search provider"), { target: { value: "tavily" } });
    const field = screen.getByLabelText("API key", { selector: "#search-key" });
    expect(field).toBeRequired();
    fireEvent.change(field, { target: { value: "tvly-secret" } });
    fireEvent.click(screen.getByRole("button", { name: "Check and save search key" }));
    expect(await screen.findByText("Search key saved.")).toBeInTheDocument();
    expect(await screen.findByText("Fallback 1")).toBeInTheDocument();
    expect(field).toHaveValue("");
    const post = calls.find((c) => c.method === "POST" && c.path.endsWith("/search/credentials"));
    expect(post?.body).toEqual({ provider: "tavily", label: "Tavily", api_key: "tvly-secret" });
    expect(document.body.textContent).not.toContain("tvly-secret");
  });

  it("makes the key optional for a keyless dev provider and shows errors", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/v1/providers": () => ({ json: PROVIDERS }),
      "GET /api/v1/credentials": () => ({ json: [] }),
      "GET /api/v1/search/providers": () => ({ json: SEARCH }),
      "GET /api/v1/search/credentials": () => ({ json: [] }),
      "POST /api/v1/search/credentials": () => ({
        status: 422,
        json: { detail: "The search provider rejected this API key." },
      }),
    });
    renderApp("/settings/providers");
    expect(await screen.findByText("No search keys yet.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Search provider"), { target: { value: "mock" } });
    expect(
      screen.getByLabelText("API key (optional)", { selector: "#search-key" }),
    ).not.toBeRequired();
    fireEvent.click(screen.getByRole("button", { name: "Check and save search key" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("rejected this API key");
    await waitFor(() => {
      expect(screen.queryByText("Search key saved.")).not.toBeInTheDocument();
    });
    expect(within(document.body).queryByTestId("search-key")).toBeNull();
  });
});
