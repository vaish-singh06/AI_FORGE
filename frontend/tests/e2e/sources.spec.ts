import { expect, test } from "@playwright/test";

const email = process.env.E2E_EMAIL ?? "";
const password = process.env.E2E_PASSWORD ?? "";
// Pages and search APIs served by the mock server from `docker compose --profile e2e`.
const pages = process.env.E2E_MOCK_PAGES_URL ?? "http://mock-llm:8080/pages";

test.describe("sources page and search console (M3)", () => {
  test.skip(!email || !password, "E2E_EMAIL / E2E_PASSWORD not set (use: make e2e)");
  test.setTimeout(120_000);

  test("search with fallback, fetch pages, read a snapshot by keyboard (TC-M3.1, TC-M3.2)", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("heading", { name: "Your projects" })).toBeVisible();

    // Two mock search providers: A (Tavily API) first, B (Brave API) as the fallback.
    await page.getByRole("link", { name: "Model providers" }).click();
    const stamp = String(Date.now());
    for (const [preset, label] of [
      ["mock", `A ${stamp}`],
      ["mock-brave", `B ${stamp}`],
    ] as const) {
      await page.getByLabel("Search provider", { exact: true }).selectOption(preset);
      await page.locator("#search-label").fill(label);
      await page.locator("#search-key").fill("e2e-search-key-0000");
      await page.getByRole("button", { name: "Check and save search key" }).click();
      await expect(page.getByTestId("search-key").filter({ hasText: label })).toBeVisible();
    }

    // A run to research into (stub run: no model).
    await page.getByRole("link", { name: "New idea" }).first().click();
    await page.getByLabel("Project title").fill("E2E sources");
    await page.getByLabel(/Describe your idea/).fill("test idea: invoices for small shops");
    const providerKey = page.getByLabel("Provider key");
    if (await providerKey.isVisible()) await providerKey.selectOption({ value: "" });
    await page.getByRole("button", { name: "Start run" }).click();
    await expect(page).toHaveURL(/\/runs\/[0-9a-f-]{36}$/);
    await page.getByRole("link", { name: "Sources and search console" }).click();
    await expect(page.getByRole("heading", { name: "Sources", exact: true })).toBeVisible();

    // TC-M3.1: five or more results from the primary, with provider, rank and snippet.
    await page.getByLabel("Search query").fill("open source invoice software");
    await page.getByRole("button", { name: "Search" }).click();
    await expect(page.getByTestId("search-provider")).toContainText("from mock");
    expect(await page.getByTestId("search-result").count()).toBeGreaterThanOrEqual(5);
    await expect(page.getByTestId("search-result").first()).toContainText("#1");
    await expect(page.getByTestId("search-warning")).toHaveCount(0);

    // TC-M3.2: the primary is down → results from the fallback, with a visible warning.
    await page.getByLabel("Search query").fill("provider down invoice software");
    await page.getByRole("button", { name: "Search" }).click();
    await expect(page.getByTestId("search-warning")).toContainText("Fell back from mock");
    await expect(page.getByTestId("search-provider")).toContainText("from mock-brave");

    // Fetch: one page twice (tracking noise), a robots-disallowed page and a JS-only page.
    await page.getByLabel(/Web addresses, one per line/).fill(
      [
        // A query unique to this test run: not in the 7-day cache from earlier runs.
        `${pages}/research/1.html?run=${stamp}`,
        `${pages}/research/1.html?utm_source=e2e&run=${stamp}#top`,
        `${pages}/private/secret.html`,
        `${pages}/spa.html`,
      ].join("\n"),
    );
    await page.getByRole("button", { name: "Fetch pages" }).click();
    const results = page.getByTestId("fetch-results");
    await expect(results).toContainText(`research/1.html?run=${stamp}: ok`);
    await expect(results).toContainText("ok (reused)");
    await expect(results).toContainText("refused – the site's robots.txt does not allow it");
    await expect(results).toContainText("unavailable – needs JavaScript");
    await expect(page.getByTestId("budget-used")).toContainText("Pages fetched: 2 of");
    await expect(page.getByTestId("source-row")).toHaveCount(2);
    const article = page.getByTestId("source-row").filter({ hasText: "Invoice tools" });
    await expect(article).toContainText("2026-10-14"); // JSON-LD date
    await expect(article).toContainText("trafilatura");

    // Open the snapshot with the keyboard only.
    const view = page.getByRole("button", { name: /View text of Invoice tools/ });
    await view.focus();
    await page.keyboard.press("Enter");
    const panel = page.getByTestId("snapshot-panel");
    await expect(panel).toBeVisible();
    await expect(panel.getByText("p1", { exact: true })).toBeVisible();
    await expect(panel).toContainText("small businesses compare price");
    await expect(page.getByTestId("snapshot-id")).toHaveText(/^[0-9a-f]{64}$/);

    // Clean up the search keys.
    page.on("dialog", (d) => void d.accept());
    await page.goto("/settings/providers");
    for (const label of [`A ${stamp}`, `B ${stamp}`]) {
      await page.getByRole("button", { name: `Delete ${label}` }).click();
      await expect(page.getByTestId("search-key").filter({ hasText: label })).toHaveCount(0);
    }
  });
});
