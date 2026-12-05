import { expect, test } from "@playwright/test";

const email = process.env.E2E_EMAIL ?? "";
const password = process.env.E2E_PASSWORD ?? "";

test.describe("research and the evidence viewer (stub run on the in-process mock web)", () => {
  test.skip(!email || !password, "E2E_EMAIL / E2E_PASSWORD not set (use: make e2e)");
  test.setTimeout(150_000);

  test("TC-M4.1 to TC-M4.4: scouts in the log, claims, quotes highlighted, unverified reasons, contradictions", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("heading", { name: "Your projects" })).toBeVisible();

    await page.getByRole("link", { name: "New idea" }).first().click();
    await page.getByLabel("Project title").fill("Hostel bill split");
    await page
      .getByLabel(/Describe your idea/)
      .fill("test idea: bill-splitting app for hostels, split rent and mess bills");
    const providerKey = page.getByLabel("Provider key");
    if (await providerKey.isVisible()) await providerKey.selectOption({ value: "" });
    await page.getByRole("button", { name: "Start run" }).click();
    await expect(page).toHaveURL(/\/runs\/[0-9a-f-]{36}$/);
    const runUrl = page.url();
    const state = page.getByTestId("run-state");
    await expect(state).toHaveText("AwaitingAnswers", { timeout: 60_000 });
    await page.getByRole("link", { name: "Answer the questions" }).click();
    await page.getByRole("button", { name: "Skip all, use defaults" }).click();
    await expect(state).toHaveText("AwaitingGateA", { timeout: 90_000 });

    // TC-M4.1: scouts show in the live log (size S stub idea: three scouts)
    const log = page.getByRole("log");
    await expect(log).toContainText("scouts planned");
    await expect(log).toContainText("Scout A started");
    await expect(log).toContainText("sources read");
    await page.getByRole("link", { name: /Evidence: claims, quotes and contradictions/ }).click();
    await expect(page.getByRole("heading", { name: "Evidence" })).toBeVisible();
    await expect(page.getByTestId("claim-count")).not.toHaveText("0 claims");
    await expect(
      page.getByRole("heading", { name: /Mission A: Market and competitors/ }),
    ).toBeVisible();

    // TC-M4.2: a claim's quote opens with the quote highlighted
    const first = page.getByTestId("claim").filter({ hasText: "Verified" }).first();
    await first
      .getByRole("button", { name: /View quote/ })
      .first()
      .click();
    const panel = page.getByTestId("quote-panel");
    await expect(panel.getByTestId("quote-mark")).toBeVisible();
    await expect(panel.getByTestId("quote-status")).toContainText("The quote was found");
    await expect(panel.getByRole("heading", { name: /Quote from/ })).toBeFocused();
    await panel.getByRole("button", { name: "Close quote" }).click();
    await expect(panel).toHaveCount(0);

    // TC-M4.3: unverified claims in red with a reason in words
    await page.getByLabel("Status", { exact: true }).selectOption("unverified");
    const bad = page.getByTestId("claim").first();
    await expect(bad).toHaveAttribute("data-status", "unverified");
    await expect(bad.getByTestId("reason")).toContainText("Not verified:");
    await page.getByLabel("Status", { exact: true }).selectOption("");

    // TC-M4.4: contradictions tab with both claims side by side
    await page.getByRole("tab", { name: "Contradictions" }).click();
    const item = page.getByTestId("contradiction").first();
    await expect(item).toContainText("₹499");
    await expect(item).toContainText("₹599");
    await expect(item.getByRole("button", { name: /View quote/ })).toHaveCount(2);

    // scouts tab: three scouts at size S, none over budget
    await page.getByRole("tab", { name: "Scouts" }).click();
    await expect(page.getByTestId("scout")).toHaveCount(3);
    await page.goto(runUrl);
    await expect(page.getByTestId("run-state")).toHaveText("AwaitingGateA");
  });
});
