import { expect, test } from "@playwright/test";

const email = process.env.E2E_EMAIL ?? "";
const password = process.env.E2E_PASSWORD ?? "";
// The fake OpenAI-compatible provider from `docker compose --profile e2e` (not a model).
const mockUrl = process.env.E2E_MOCK_LLM_URL ?? "http://mock-llm:8080/v1";

test.describe("bring your own key (TC-M1.9)", () => {
  test.skip(!email || !password, "E2E_EMAIL / E2E_PASSWORD not set (use: make e2e)");
  test.setTimeout(60_000);

  test("add a provider key, see its models, start a run with a chosen model", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("heading", { name: "Your projects" })).toBeVisible();

    await page.getByRole("link", { name: "Model providers" }).click();
    await expect(page.getByRole("heading", { name: "Model providers" })).toBeVisible();
    const label = `mock ${Date.now()}`;
    // The model-key form (the page also has a search-key form with similar fields).
    const form = page.locator("form").filter({ hasText: "Add a provider key" });

    // A rejected key is refused and nothing is saved.
    await form.getByLabel("Provider", { exact: true }).selectOption("custom");
    await form.getByLabel("Label (optional)").fill(label);
    await form.getByLabel("Base URL").fill(mockUrl);
    await form.getByLabel(/API key/).fill("bad-key");
    await form.getByRole("button", { name: "Check and save key" }).click();
    await expect(form.getByRole("alert")).toContainText("rejected this API key");

    // A working key is validated, its models listed, and the key field cleared.
    await form.getByLabel(/API key/).fill("mock-key-0000-1234");
    await form.getByRole("button", { name: "Check and save key" }).click();
    await expect(page.getByText(/1 models available/)).toBeVisible();
    await expect(form.getByLabel(/API key/)).toHaveValue("");
    const row = page.getByRole("listitem").filter({ hasText: label });
    await expect(row).toContainText("key …1234");
    await expect(page.locator("body")).not.toContainText("mock-key-0000");

    // Start a run with that model; its price is unknown, so the user enters one.
    await page.getByRole("link", { name: "New idea" }).first().click();
    await page.getByLabel("Project title").fill("E2E own model");
    await page.getByLabel(/Describe your idea/).fill("test idea: a run that uses my own provider");
    await page
      .getByLabel("Provider key")
      .selectOption({ label: `${label} (Other OpenAI-compatible endpoint)` });
    await expect(page.getByLabel("Model")).toHaveValue("mock-small");
    await page.getByLabel("Input price").fill("1");
    await page.getByLabel("Output price").fill("2");
    await page.getByRole("button", { name: "Start run" }).click();
    await expect(page.getByTestId("run-model")).toHaveText("mock-small (custom)");

    // Clean up: delete the key.
    page.on("dialog", (d) => void d.accept());
    await page.getByRole("link", { name: "Model providers" }).click();
    const deleted = page.waitForResponse(
      (r) => r.request().method() === "DELETE" && r.url().includes("/api/v1/credentials/"),
    );
    await page.getByRole("button", { name: `Delete ${label}` }).click();
    expect((await deleted).status(), "DELETE /credentials/{id} status").toBe(204);
    await expect(page.getByRole("listitem").filter({ hasText: label })).toHaveCount(0);
  });
});
