import { expect, test, type Page } from "@playwright/test";
const url = "http://127.0.0.1:3192/#switch";
async function verify(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "모델 교체 비교" });
  const cards = root.locator(".ms-cards strong");
  const grid = root.locator(".ms-grid");
  const rows = root.locator("tbody td");
  await expect(root.locator(".ms-early")).toHaveText([
    "기한 내 미승인 1건",
    "기한 내 미승인 10건",
  ]);
  await expect(cards).toHaveText(["3 / 16쌍", "6 / 16쌍"]);
  await expect(root.locator(".ms-cards .ho-muted")).toHaveText([
    "전체 재질의 1회",
    "전체 재질의 10회",
  ]);
  await expect(root.locator(".ms-summary")).toContainText("둘 다 오답 8쌍");
  await expect(grid.getByRole("button")).toHaveCount(16);
  await expect(rows).toHaveText([
    "승인",
    "거절",
    "승인",
    "승인",
    "거절",
    "거절",
  ]);
  await expect(root.locator(".bd-decision")).toContainText("교체 보류");
  await expect(root.locator(".bd-decision")).toContainText("23건 중 16건");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  await root
    .getByRole("button", { name: "기존 판정", exact: true })
    .press("Enter");
  await expect(root.locator(".ms-early")).toHaveText([
    "기한 내 미승인 0건",
    "기한 내 미승인 7건",
  ]);
  await expect(cards).toHaveText(["16 / 16쌍", "9 / 16쌍"]);
  await expect(rows).toHaveText([
    "승인",
    "검토",
    "승인",
    "거절",
    "거절",
    "거절",
  ]);
  await expect(grid.getByRole("button", { name: /^59초/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await root.getByRole("button", { name: "근거 대조 후", exact: true }).click();
  await expect(cards).toHaveText(["16 / 16쌍", "16 / 16쌍"]);
  await expect(grid.locator(".ms-miss")).toHaveCount(0);
  await expect(rows).toHaveText([
    "승인",
    "승인",
    "승인",
    "거절",
    "거절",
    "거절",
  ]);
  await grid.getByRole("button", { name: /^15초/ }).press("Enter");
  await root.getByRole("button", { name: "최초 응답", exact: true }).click();
  await expect(rows).toHaveText([
    "거절",
    "승인",
    "승인",
    "거절",
    "거절",
    "거절",
  ]);
  await expect(root.locator(".ms-detail")).toContainText(
    "0.5B 승인 / 1.5B 미실행",
  );
  expect(
    await root.evaluate(
      (r) =>
        r.scrollWidth <= r.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}
test("review matched model changes on the public demo", async ({
  page,
}, info) => {
  await page.goto(url);
  await expect(page.getByRole("link", { name: "모델 교체" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.locator(".period strong")).toHaveText(["0.5B", "1.5B"]);
  await verify(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/switch-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "경계 검증", exact: true }).click();
  await expect(page.locator("#switch-panel")).toBeHidden();
  await expect(page.locator(".period strong")).toHaveText(["승인", "거절"]);
});
test("inspect the same three stages via the API", async ({ page }) => {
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
  await page.getByRole("button", { name: "모델 교체", exact: true }).click();
  await verify(page);
});
for (const field of [
  "release",
  "decision",
  "retry",
  "count",
  "margin",
  "trace",
]) {
  test("hide altered model evidence " + field, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const r = data.model_switch;
      if (field === "release") r.audit.release_evidence = true;
      if (field === "decision") r.audit.decision = "gain";
      if (field === "retry") r.audit.challenger_retries--;
      if (field === "count") r.audit.raw.neither--;
      if (field === "margin")
        r.comparisons[1].seconds = r.comparisons[0].seconds;
      if (field === "trace")
        r.comparisons[0].challenger.outside.candidate = "승인";
      await route.fulfill({ response, json: data });
    });
    await page.goto(url);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#switch-panel")).toBeHidden();
  });
}
