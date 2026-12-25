import { expect, test, type Page } from "@playwright/test";
const url = "http://127.0.0.1:3192/#probe";
const panel = (p: Page) => p.getByRole("region", { name: "질문 제거 실험" });
async function check(page: Page) {
  const root = panel(page);
  await expect(root.locator(".qp-banner")).toContainText("질문 제거안 중단");
  await expect(root.locator(".qp-score strong")).toHaveText("47 → 44 / 48");
  await expect(root.locator(".qp-matrix .qp-regressed")).toHaveCount(3);
  await expect(root.getByRole("cell")).toHaveText([
    "30",
    "25",
    "11",
    "13",
    "47",
    "44",
  ]);
  await root.getByRole("button", { name: "v7 기존" }).press("Enter");
  await expect(root.locator(".qp-score strong")).toHaveText("46 → 46 / 48");
  await expect(root.locator(".qp-matrix .qp-regressed")).toHaveCount(0);
  await expect(root.getByRole("cell")).toHaveText([
    "31",
    "33",
    "15",
    "13",
    "46",
    "46",
  ]);
  await root.locator("summary").click();
  await expect(root.locator("details p").last()).toContainText("탐색 실험");
  expect(
    await root.evaluate(
      (r) =>
        r.scrollWidth <= r.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}
test("a rejected change leaves the independent evaluation intact", async ({
  page,
}, info) => {
  await page.goto(url);
  await expect(page.getByRole("link", { name: "질문 제거" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/probe-" + info.project.name + ".png",
      fullPage: true,
    });
  await check(page);
  await page.getByRole("link", { name: "독립 평가" }).click();
  await expect(panel(page)).toBeHidden();
  const holdout = page.getByRole("region", { name: "반품 독립 평가" });
  await expect(holdout).toBeVisible();
  await expect(holdout.locator(".ho-tile strong").first()).toHaveText(
    "30 → 47 / 48",
  );
});
test("compare question omission in the model workspace", async ({ page }) => {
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
  await page.getByRole("button", { name: "질문 제거", exact: true }).click();
  await check(page);
});
for (const change of ["release", "decision", "score"]) {
  test("refuse a changed probe " + change, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      if (change === "release") json.return_probe.audit.release_evidence = true;
      else if (change === "decision")
        json.return_probe.audit.decision = "retest";
      else json.return_probe.v8.omitted.guarded_correct++;
      await route.fulfill({ response, json });
    });
    await page.goto(url);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(panel(page)).toBeHidden();
  });
}
