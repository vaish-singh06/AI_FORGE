import { expect, test } from "@playwright/test";

test("home page shows a healthy backend", async ({ page }) => {
  const violations: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error" && /Content Security Policy/i.test(msg.text())) {
      violations.push(msg.text());
    }
  });

  await page.goto("/");
  await expect(page).toHaveTitle("Home · FORGE");
  await expect(page.getByRole("status")).toHaveText("Backend: healthy", { timeout: 15_000 });
  expect(violations).toEqual([]);
});

test("unknown routes show not found", async ({ page }) => {
  await page.goto("/does-not-exist");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
});
