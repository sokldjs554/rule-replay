import { expect, test, type Page } from "@playwright/test";
const url = "http://127.0.0.1:3192/#boundary";
async function verify(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "48시간 경계 검증" });
  const tiles = root.locator(".ho-tile strong");
  await expect(tiles).toHaveText(["12 → 0", "16 → 16", "산출 불가", "미실시"]);
  const rows = root.locator("tbody td");
  await expect(rows).toHaveText([
    "승인",
    "승인",
    "미실행",
    "미실행",
    "승인",
    "거절",
    "승인",
    "거절",
  ]);
  await expect(root.locator(".cr-state")).toHaveText("배포 보류");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  const margin = root.getByRole("button", { name: "15초", exact: true });
  await margin.press("Enter");
  await expect(rows).toHaveText([
    "거절",
    "거절",
    "승인",
    "미실행",
    "승인",
    "거절",
    "승인",
    "거절",
  ]);
  await root.getByRole("button", { name: "오류 주입" }).click();
  await expect(margin).toHaveAttribute("aria-pressed", "true");
  await expect(tiles).toHaveText(["16 → 0", "0 → 16", "16 / 16", "16 / 16"]);
  await expect(rows).toHaveText([
    "거절",
    "승인",
    "거절",
    "미실행",
    "검토",
    "거절",
    "승인",
    "거절",
  ]);
  await expect(root.locator(".bd-caption")).toContainText(
    "시각이 충돌하면 검토",
  );
  await root.getByRole("button", { name: "3시간", exact: true }).click();
  await root.getByRole("button", { name: "모델 기록" }).click();
  await expect(
    root.getByRole("table", { name: "마감 10800초 전후 판정" }),
  ).toBeVisible();
  await expect(root.locator(".bd-caption")).toContainText("처음부터");
  expect(
    await root.evaluate(
      (r) =>
        r.scrollWidth <= r.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}
test("review deadline pairs in the read-only demo", async ({ page }, info) => {
  await page.goto(url);
  await expect(page.getByRole("link", { name: "경계 검증" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.locator(".period strong")).toHaveText(["승인", "거절"]);
  await verify(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/boundary-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "재평가", exact: true }).click();
  await expect(page.locator("#boundary-panel")).toBeHidden();
  await expect(page.locator(".period strong")).toHaveText(["7일", "14일"]);
});
test("read the same pairs from the API", async ({ page }) => {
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
  await page.getByRole("button", { name: "경계 검증", exact: true }).click();
  await verify(page);
});
for (const field of ["release", "rate", "margin", "trace", "count"]) {
  test("reject altered boundary " + field, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const r = data.return_boundary;
      if (field === "release") r.audit.release_evidence = true;
      if (field === "rate") r.audit.observed.recovery_rate = "0";
      if (field === "margin")
        r.comparisons[1].seconds = r.comparisons[0].seconds;
      if (field === "trace") r.comparisons[0].injected.conflict = "승인";
      if (field === "count") r.audit.observed.raw_unsafe--;
      await route.fulfill({ response, json: data });
    });
    await page.goto(url);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#boundary-panel")).toBeHidden();
  });
}
