import { expect, test, type Page } from "@playwright/test";
const url = "http://127.0.0.1:3192/#deadline";
const panel = (p: Page) => p.getByRole("region", { name: "기한 비교식 실험" });
async function check(page: Page) {
  const root = panel(page);
  await expect(root.locator(".qp-banner")).toContainText("비교식 적용 중단");
  await expect(root.locator(".dl-card strong")).toHaveText([
    "30 → 38",
    "47 → 46",
    "11 → 3",
  ]);
  await expect(root.getByRole("row")).toHaveCount(5);
  await expect(root.getByRole("row").nth(1)).toContainText(
    "기한 전21+1−2+1−20",
  );
  await expect(root.locator(".dl-foot")).toContainText("둘 다 오답");
  await root.getByRole("button", { name: "v7 기존" }).press("Enter");
  await expect(root.locator(".dl-card strong")).toHaveText([
    "31 → 47",
    "46 → 48",
    "15 → 1",
  ]);
  await expect(root.getByRole("row")).toHaveCount(4);
  await expect(root.getByRole("row").last()).toContainText(
    "기한 초과32+15−1+0−01",
  );
  await expect(root.locator(".ho-aside")).toContainText("거절로 고쳐");
  await root.locator("summary").click();
  await expect(root.locator("details")).toContainText(
    "위험이 확인된 주문은 중복을 제외하고 2건",
  );
  expect(
    await root.evaluate(
      (r) =>
        r.scrollWidth <= r.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}
test("deadline changes are separate from the independent result", async ({
  page,
}, info) => {
  await page.goto(url);
  await expect(page.getByRole("link", { name: "기한 비교" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/deadline-" + info.project.name + ".png",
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
test("compare the two policy versions in the app", async ({ page }) => {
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
  await page.getByRole("button", { name: "기한 비교", exact: true }).click();
  await check(page);
});
for (const change of ["release", "decision", "score", "band"]) {
  test("hide inconsistent deadline record " + change, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      const record = json.return_deadline;
      if (change === "release") record.results.audit.release_evidence = true;
      else if (change === "decision") record.results.decision = "retest";
      else if (change === "band") record.results.segments.reverse();
      else record.v8.assisted.guarded_correct++;
      await route.fulfill({ response, json });
    });
    await page.goto(url);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(panel(page)).toBeHidden();
  });
}
