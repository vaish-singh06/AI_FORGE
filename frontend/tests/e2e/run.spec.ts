import { expect, test } from "@playwright/test";

const email = process.env.E2E_EMAIL ?? "";
const password = process.env.E2E_PASSWORD ?? "";

test.describe("stub run through the UI", () => {
  test.skip(!email || !password, "E2E_EMAIL / E2E_PASSWORD not set (use: make e2e)");
  test.setTimeout(120_000);

  test("sign in, start an idea, answer, confirm the brief, approve gates A/B/C, reach Delivered (TC-M1.1)", async ({
    page,
  }) => {
    const violations: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error" && /Content Security Policy/i.test(msg.text())) {
        violations.push(msg.text());
      }
    });

    await page.goto("/login");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("heading", { name: "Your projects" })).toBeVisible();

    await page.getByRole("link", { name: "New idea" }).first().click();
    await page.getByLabel("Project title").fill("E2E hostel bills");
    await page
      .getByLabel(/Describe your idea/)
      .fill("test idea: split mess bills between roommates");
    // Stub run: pick "no model" if the user has provider keys (the form defaults to the first).
    const providerKey = page.getByLabel("Provider key");
    if (await providerKey.isVisible()) await providerKey.selectOption({ value: "" });
    await page.getByRole("button", { name: "Start run" }).click();
    await expect(page).toHaveURL(/\/runs\/[0-9a-f-]{36}$/);

    const state = page.getByTestId("run-state");
    // M2 intake: accept every default, then confirm the brief as it is.
    await expect(state).toHaveText("AwaitingAnswers", { timeout: 60_000 });
    await page.getByRole("link", { name: "Answer the questions" }).click();
    await page.getByRole("button", { name: "Skip all, use defaults" }).click();
    await expect(state).toHaveText("AwaitingBrief", { timeout: 60_000 });
    await page.getByRole("link", { name: "Review the brief" }).click();
    await page.getByRole("button", { name: "Confirm brief" }).click();
    for (const gate of ["A", "B", "C"]) {
      // State changes arrive live over SSE: there is no reload anywhere in this test.
      await expect(state).toHaveText(`AwaitingGate${gate}`, { timeout: 60_000 });
      await page.getByRole("button", { name: `Approve Gate ${gate}` }).click();
    }
    await expect(state).toHaveText("Delivered", { timeout: 60_000 });
    await expect(page.getByRole("log")).toContainText("Run delivered");
    const plan = page.getByRole("button", { name: /Implementation plan v1/ });
    await expect(plan).toBeVisible();
    await plan.click();
    await expect(page.getByText(/"title": "Plan for E2E hostel bills"/)).toBeVisible();
    expect(violations).toEqual([]);
  });
});
