import { expect, test } from "@playwright/test";

const email = process.env.E2E_EMAIL ?? "";
const password = process.env.E2E_PASSWORD ?? "";

test.describe("intake and clarification (M2)", () => {
  test.skip(!email || !password, "E2E_EMAIL / E2E_PASSWORD not set (use: make e2e)");
  test.setTimeout(120_000);

  test("questions → answer one → skip the rest → edit the brief → confirm (TC-M2.4, TC-M2.5)", async ({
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
    await page.getByLabel("Project title").fill("E2E club events");
    await page
      .getByLabel(/Describe your idea/)
      .fill("Club leads post events with a seat limit; students sign up and get reminders.");
    // A file the browser refuses never reaches the server.
    await page.getByLabel(/^Files/).setInputFiles({
      name: "tool.exe",
      mimeType: "application/octet-stream",
      buffer: Buffer.from("MZ"),
    });
    await expect(page.getByText(/tool.exe: only PDF/)).toBeVisible();
    const providerKey = page.getByLabel("Provider key");
    if (await providerKey.isVisible()) await providerKey.selectOption({ value: "" });
    await page.getByRole("button", { name: "Start run" }).click();
    await expect(page).toHaveURL(/\/runs\/[0-9a-f-]{36}$/);

    const state = page.getByTestId("run-state");
    await expect(state).toHaveText("AwaitingAnswers", { timeout: 60_000 });
    await page.getByRole("link", { name: "Answer the questions" }).click();
    await expect(page.getByTestId("size-badge")).toHaveText("S");
    await expect(page.getByTestId("progress")).toContainText("0 of 3 answered");
    await page
      .getByRole("group", { name: "Suggestions for Q-1" })
      .getByRole("button")
      .nth(1)
      .click();
    await expect(page.getByTestId("progress")).toContainText("1 of 3 answered");
    await expect(page.getByTestId("progress")).toContainText("saved", { timeout: 10_000 });
    // Autosave survives a reload.
    await page.reload();
    await expect(page.getByTestId("progress")).toContainText("1 of 3 answered");
    await page.getByRole("button", { name: "Skip the rest, use defaults" }).click();

    await expect(state).toHaveText("AwaitingBrief", { timeout: 60_000 });
    await page.getByRole("link", { name: "Review the brief" }).click();
    await expect(page.getByText("default answer").first()).toBeVisible();
    await page.getByRole("button", { name: "Add feature" }).click();
    await page.getByRole("button", { name: "Remove feature 1" }).click();
    await page.getByLabel("New non-goals").fill("No payments");
    await page
      .getByRole("group", { name: "Non-goals" })
      .getByRole("button", { name: "Add" })
      .click();
    await page.getByRole("button", { name: "Confirm brief" }).click();
    await expect(state).not.toHaveText("AwaitingBrief", { timeout: 30_000 });

    // The confirmed brief is v2 with the edits; v1 is kept.
    await page.getByRole("link", { name: "Idea brief (view or edit)" }).click();
    await expect(page.getByRole("button", { name: "v2 (latest)" })).toBeVisible();
    await expect(page.getByLabel("Non-goals 1", { exact: true })).toHaveValue("No payments");
    await expect(page.getByLabel("Feature 1", { exact: true })).toHaveValue("New feature");
    await page.getByRole("button", { name: "v1", exact: true }).click();
    await expect(page.getByText(/Viewing v1/)).toBeVisible();
    expect(violations).toEqual([]);
  });

  test("keyboard only: choose a suggestion and skip the rest (AC-P4.2)", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.keyboard.press("Enter");
    await expect(page.getByRole("heading", { name: "Your projects" })).toBeVisible();
    await page.goto("/new");
    await page.getByLabel("Project title").fill("E2E keyboard");
    await page.getByLabel(/Describe your idea/).fill("A shared calendar for hostel common rooms.");
    const providerKey = page.getByLabel("Provider key");
    if (await providerKey.isVisible()) await providerKey.selectOption({ value: "" });
    await page.getByRole("button", { name: "Start run" }).focus();
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("run-state")).toHaveText("AwaitingAnswers", { timeout: 60_000 });
    await page.getByRole("link", { name: "Answer the questions" }).focus();
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("progress")).toContainText("0 of 3 answered");

    const focusedText = async () => (await page.locator(":focus").textContent()) ?? "";
    const tabTo = async (pattern: RegExp) => {
      for (let i = 0; i < 40; i++) {
        await page.keyboard.press("Tab");
        if (pattern.test(await focusedText())) return;
      }
      throw new Error(`could not reach ${String(pattern)} with Tab`);
    };
    await tabTo(/^Android$/);
    await page.keyboard.press("Space");
    await expect(page.getByTestId("progress")).toContainText("1 of 3 answered");
    await tabTo(/^Skip the rest, use defaults$/);
    await page.keyboard.press("Enter");
    await expect(page.getByTestId("run-state")).toHaveText(/Briefing|AwaitingBrief/, {
      timeout: 30_000,
    });
  });
});
