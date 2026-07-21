import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const browserErrors = new WeakMap<Page, string[]>();

test.beforeEach(async ({ page }) => {
  const consoleErrors: string[] = [];
  browserErrors.set(page, consoleErrors);
  page.on("console", (message) => {
    if (message.type() === "error") {
      consoleErrors.push(message.text());
    }
  });
  page.on("pageerror", (error) => consoleErrors.push(error.message));
  await page.goto("/midmarket-cards/demo?fixture=ready");
  await expect(page.getByRole("heading", { name: "Commercial Card Advisor" })).toBeVisible();
});

test.afterEach(async ({ page }) => {
  expect(browserErrors.get(page) ?? []).toEqual([]);
});

test("desktop fixture supports comparison, consent, and a nonblank screenshot", async ({
  page,
}, testInfo) => {
  test.skip(testInfo.project.name !== "desktop-chromium", "Desktop-only workspace assertion");

  const regions = page.locator(".control-rail, .conversation-region, .insight-region");
  await expect(regions).toHaveCount(3);
  for (const region of await regions.all()) {
    const box = await region.boundingBox();
    expect(box?.width).toBeGreaterThan(200);
    expect(box?.height).toBeGreaterThan(500);
  }

  const compare = page.getByRole("button", { name: "Compare products" });
  await compare.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog", { name: "Compare products" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(compare).toBeFocused();

  await page.getByRole("button", { name: "Request follow-up" }).click();
  const confirm = page.getByRole("button", { name: "Confirm and request" });
  await expect(confirm).toBeDisabled();
  await page.getByRole("checkbox").check();
  await confirm.click();
  await expect(page.getByText("Follow-up requested")).toBeVisible();

  const accessibility = await new AxeBuilder({ page }).analyze();
  expect(accessibility.violations).toEqual([]);
  await page.screenshot({
    path: testInfo.outputPath("desktop-workspace.png"),
    fullPage: true,
  });
});

test("mobile fixture exposes stable tabs and a full-screen comparison", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "mobile-chromium", "Mobile-only workspace assertion");

  await expect(page.getByRole("tab", { name: "conversation" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.getByRole("tab", { name: "recommendations" }).click();
  await expect(page.getByText("Available credit")).toBeVisible();
  await page.getByRole("button", { name: "Compare products" }).click();
  const dialog = page.getByRole("dialog", { name: "Compare fictional products" });
  await expect(dialog).toBeVisible();
  const box = await dialog.boundingBox();
  expect(box?.width).toBeGreaterThan(400);
  expect(box?.height).toBeGreaterThan(800);
  await page.keyboard.press("Escape");

  await page.screenshot({
    path: testInfo.outputPath("mobile-workspace.png"),
    fullPage: true,
  });
});

test("degradation remains scoped to the requested resource", async ({ page }) => {
  await page.goto("/midmarket-cards/demo?fixture=search-error");
  if (test.info().project.name === "mobile-chromium") {
    await page.getByRole("tab", { name: "recommendations" }).click();
  }
  await expect(page.getByRole("alert")).toContainText(
    "Product search is temporarily unavailable",
  );
  await expect(page.locator('[role="log"]')).toBeAttached();
  await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
});