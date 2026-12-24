import { expect, test, type Page } from "@playwright/test";
const url = "http://127.0.0.1:3192/#retest";
async function verify(page: Page) {
  const root = page.getByRole("region", { name: "새 주문 독립 재평가" });
  await expect(root.locator(".re-tile .ho-muted")).toHaveText([
    "48건",
    "19건",
    "29건",
  ]);
  await expect(root.locator(".re-line strong")).toHaveText([
    "47 → 48",
    "19 → 19",
    "28 → 29",
  ]);
  await expect(root.locator(".re-deltas strong")).toHaveText([
    "+2.08%p",
    "+2.13%p",
  ]);
  await expect(root.locator(".re-audit")).toContainText(
    "새 조건에서 개선 근거 부족",
  );
  await expect(root.locator(".cr-state")).toHaveText("배포 보류");
  await root.getByRole("button", { name: "v7 기존" }).press("Enter");
  await expect(root.locator(".re-tile .ho-muted")).toHaveText([
    "48건",
    "17건",
    "31건",
  ]);
  await expect(root.locator(".re-line strong")).toHaveText([
    "46 → 48",
    "17 → 17",
    "29 → 31",
  ]);
  await expect(root.locator(".re-deltas strong")).toHaveText([
    "+4.17%p",
    "+2.50%p",
  ]);
  await root.getByRole("button", { name: "v8 변경" }).click();
  await root.locator("summary").click();
  await expect(root.locator("details")).toContainText("불일치한 9개");
  await root.locator("summary").click();
  expect(
    await root.evaluate(
      (r) =>
        r.scrollWidth <= r.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}
test("separate order changes from new conditions", async ({ page }, info) => {
  await page.goto(url);
  await expect(
    page.getByRole("link", { name: "재평가", exact: true }),
  ).toHaveAttribute("aria-current", "page");
  await verify(page);
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/retest-" + info.project.name + ".png",
      fullPage: true,
    });
  await page.getByRole("link", { name: "근거 대조", exact: true }).click();
  await expect(page.locator("#corroboration-panel")).toBeVisible();
});
test("expose the same read-only results from model comparison", async ({
  page,
}) => {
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
  await page.getByRole("button", { name: "재평가", exact: true }).click();
  await verify(page);
});
for (const field of ["approval", "count", "judgment", "review", "delta"]) {
  test("reject altered retest " + field, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const r = data.return_retest;
      if (field === "approval") r.result.release_evidence = true;
      if (field === "count") r.v8.novel.after++;
      if (field === "judgment") r.result.decision = "go";
      if (field === "review") r.review.issues--;
      if (field === "delta") r.result.v7.overall.micro = "2";
      await route.fulfill({ response, json: data });
    });
    await page.goto(url);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#retest-panel")).toBeHidden();
  });
}
