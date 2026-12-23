import { expect, test, type Page } from "@playwright/test";
const url = "http://127.0.0.1:3192/#holdout";
const panel = (p: Page) => p.getByRole("region", { name: "반품 독립 평가" });
async function compare(page: Page) {
  const root = panel(page);
  const button = (name: string) =>
    root.getByRole("button", { name, exact: true });
  await expect(root.locator(".ho-tile strong")).toHaveText([
    "30 → 47 / 48",
    "+35.42%p",
    "11 → 0",
    "미해결 1건",
  ]);
  await expect(root.locator(".ho-aside")).toContainText("정답인 승인");
  await button("시행 전 구매 0 → 8").press("Enter");
  await expect(root.locator(".ho-aside")).toContainText("정답은 검토");
  await button("v7 기존").click();
  await expect(root.locator(".ho-tile strong")).toHaveText([
    "31 → 46 / 48",
    "+31.25%p",
    "15 → 0",
    "미해결 2건",
  ]);
  await expect(button("시행 전 구매 6 → 8")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await button("신선 48시간 초과 0 → 8").click();
  await expect(root.locator(".ho-aside")).toContainText("오승인 8건");
  await root.locator("summary").click();
  await expect(root.locator(".ho-note")).toContainText("0.00006104");
  expect(
    await root.evaluate(
      (r) =>
        r.scrollWidth <= r.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}
test("independent return evaluation in the public demo", async ({
  page,
}, info) => {
  await page.goto(url);
  await expect(page.getByRole("link", { name: "독립 평가" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/holdout-" + info.project.name + ".png",
      fullPage: true,
    });
  await compare(page);
  await page.getByRole("link", { name: "실행 기록" }).click();
  await expect(panel(page)).toBeHidden();
});
test("model workspace uses the same aggregate", async ({ page }) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "일반 상품 반품 기한 연장" }),
  ).toBeVisible();
  const menu = page.getByRole("button", { name: "메뉴 열기" });
  if (await menu.isVisible()) await menu.click();
  await page
    .getByRole("navigation")
    .getByText("모델 비교", { exact: true })
    .click();
  await page.getByRole("button", { name: "독립 평가", exact: true }).click();
  await compare(page);
});
for (const mismatch of ["release", "count"]) {
  test("hide invalid independent evaluation " + mismatch, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      if (mismatch === "release")
        json.return_holdout.results.release_evidence = true;
      else json.return_holdout.results.v8.after_correct++;
      await route.fulfill({ response, json });
    });
    await page.goto(url);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(panel(page)).toBeHidden();
  });
}
