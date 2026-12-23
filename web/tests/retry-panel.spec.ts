import { expect, test, type Page } from "@playwright/test";
const url = "http://127.0.0.1:3192/#retry";
const panel = (page: Page) =>
  page.getByRole("region", { name: "선택적 재질의" });

async function check(page: Page) {
  const root = panel(page);
  await expect(root.locator(".rt-banner")).toContainText(
    "총 3회 다시 물어 미해결 주문 2건",
  );
  await expect(root.locator(".dl-card strong")).toHaveText([
    "47 → 48",
    "1 / 48",
    "221",
  ]);
  await expect(root.getByRole("row").nth(2).getByRole("cell")).toHaveText([
    "46 / 48",
    "1",
    "2",
  ]);
  await expect(root.getByRole("row").nth(3).getByRole("cell")).toHaveText([
    "48 / 48",
    "1",
    "0",
  ]);
  await expect(root.locator(".dl-safe")).toHaveText(
    "오승인 0건 · 규칙 위반 0건 · 누락 0건",
  );
  await root.getByRole("button", { name: "v7 기존" }).press("Enter");
  await expect(root.locator(".dl-card strong")).toHaveText([
    "46 → 48",
    "2 / 48",
    "438",
  ]);
  await expect(root.getByRole("row").nth(2).getByRole("cell")).toHaveText([
    "48 / 48",
    "2",
    "0",
  ]);
  await root.locator("summary").click();
  await expect(root.locator("details")).toContainText(
    "입력 641토큰과 출력 18토큰",
  );
  await expect(root.locator("details")).toContainText("총 21,311토큰");
  expect(
    await root.evaluate(
      (r) =>
        r.scrollWidth <= r.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}

test("selective retry leaves the earlier comparison unchanged", async ({
  page,
}, info) => {
  await page.goto(url);
  await expect(page.getByRole("link", { name: "재질의" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/retry-" + info.project.name + ".png",
      fullPage: true,
    });
  await check(page);
  await page.getByRole("link", { name: "기한 비교" }).click();
  await expect(panel(page)).toBeHidden();
  await expect(page.locator("#deadline-panel .qp-banner")).toContainText(
    "비교식 적용 중단",
  );
});
test("selective retry in model comparison", async ({ page }) => {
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
  await page.getByRole("button", { name: "재질의", exact: true }).click();
  await check(page);
});
for (const fault of ["release", "decision", "calls", "usage", "violations"]) {
  test("reject invalid retry summary " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      const d = json.return_retry;
      if (fault === "release") d.results.release_evidence = true;
      else if (fault === "decision") d.results.decision = "stop";
      else if (fault === "calls") d.results.v7.attempts++;
      else if (fault === "usage") d.v8.extra_input++;
      else d.results.v8.violations++;
      await route.fulfill({ response, json });
    });
    await page.goto(url);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(panel(page)).toBeHidden();
  });
}
