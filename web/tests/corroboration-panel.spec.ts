import { expect, test, type Page } from "@playwright/test";
const url = "http://127.0.0.1:3192/#corroboration";
async function verify(page: Page) {
  const root = page.getByRole("region", { name: "반복 거절 근거 대조" });
  const outcomes = root.locator(".cr-stats strong");
  await expect(root.locator(".cr-row span")).toHaveText([
    "46 → 48 / 48",
    "46 → 48 / 48",
  ]);
  await expect(outcomes).toHaveText(["승인 제안 4개", "검토 유지 0개"]);
  for (const [name, text] of [
    ["근거 누락", "다시 계산할 수 없습니다"],
    ["키 불일치", "연결 키"],
    ["시행 전 신청", "다음 날"],
    ["기한 불일치", "하루"],
  ]) {
    const button = root.getByRole("button", { name });
    await button.press("Enter");
    await expect(button).toHaveAttribute("aria-pressed", "true");
    await expect(root.locator(".cr-result")).toContainText(text);
    await expect(outcomes).toHaveText(["승인 제안 0개", "검토 유지 4개"]);
    await expect(root.locator(".cr-state")).toHaveText("배포 보류");
    expect(
      await root.evaluate(
        (r) =>
          r.scrollWidth <= r.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
  await root.getByRole("button", { name: "원자료" }).click();
  await expect(outcomes).toHaveText(["승인 제안 4개", "검토 유지 0개"]);
}
test("show the offline corrections and all four controls", async ({
  page,
}, info) => {
  await page.goto(url);
  await expect(
    page.getByRole("link", { name: "근거 대조", exact: true }),
  ).toHaveAttribute("aria-current", "page");
  await verify(page);
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path:
        process.env.RR_CAPTURE + "/corroboration-" + info.project.name + ".png",
      fullPage: true,
    });
  await page.getByRole("link", { name: "잔여 실패" }).click();
  await expect(page.locator(".rs-metrics strong")).toHaveText([
    "4개",
    "0개",
    "0건",
  ]);
});
test("same controls in the model comparison", async ({ page }) => {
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
  await page.getByRole("button", { name: "근거 대조", exact: true }).click();
  await verify(page);
});
for (const key of ["approval", "duplicate", "release", "counts"]) {
  test("invalid corroboration data fails closed " + key, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      const d = json.return_corroboration;
      if (key === "approval") d.controls[0].proposed = 1;
      else if (key === "duplicate") d.controls[0] = d.controls[1];
      else if (key === "release") d.audit.release_evidence = true;
      else d.v7.after--;
      await route.fulfill({ response, json });
    });
    await page.goto(url);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#corroboration-panel")).toBeHidden();
  });
}
