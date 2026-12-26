import { expect, test, type Page } from "@playwright/test";
const site = "http://127.0.0.1:3192/";
async function inspect(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "접수 복구 배포 심사" });
  const select = root.getByLabel("장애 조건");
  const status = root.locator(".rg-status"),
    totals = root.locator(".rg-totals strong");
  const changes = root.locator(".rg-line b");
  await expect(select).toHaveValue("swapped");
  await expect(select.locator("option")).toHaveCount(5);
  await expect(status).toHaveText(["배포 보류", "배포 차단"]);
  await expect(totals).toHaveText(Array(6).fill("70건"));
  await expect(changes).toHaveText([
    "기존 확정 유지 → 회귀",
    "이관 대기 → 허위 완료",
  ]);
  await expect(root.locator(".rg-violation")).toHaveText([
    "필수 변경 위반",
    "허위 완료 1건",
  ]);
  await expect(root.locator(".rg-line strong")).toHaveText([
    "확정 → 미확정",
    "일치 유지",
    "0건 → 1건",
    "미확정 → 확정",
    "불일치 유지",
    "1건 → 0건",
  ]);
  await expect(root.locator(".rg-note")).toContainText("심사 전에 거부");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  await select.selectOption("missed");
  await expect(status).toHaveText(["배포 보류", "배포 보류"]);
  await expect(root.locator(".rg-unknown")).toHaveText("필수 변경 미확인");
  await root.getByRole("button", { name: "0.5B", exact: true }).press("Enter");
  await expect(select).toHaveValue("missed");
  await expect(totals).toHaveText(["7건", "7건", "7건", "6건", "7건", "8건"]);
  for (const [condition, confirmed, saved, tickets, finding] of [
    ["missed", "6건", "7건", "8건", "미회복"],
    ["no-proof", "7건", "6건", "7건", "허위 완료"],
    ["no-ticket", "7건", "7건", "6건", "이관 오류"],
    ["duplicate-ticket", "7건", "7건", "8건", "이관 오류"],
    ["swapped", "7건", "7건", "7건", "회귀"],
  ]) {
    await select.selectOption(condition);
    await expect(status).toHaveText([
      "배포 보류",
      condition === "missed" ? "배포 보류" : "배포 차단",
    ]);
    await expect(totals).toHaveText([
      "7건",
      "7건",
      "7건",
      confirmed,
      saved,
      tickets,
    ]);
    await expect(changes.first()).toContainText(finding);
    expect(
      await root.evaluate(
        (r) =>
          r.scrollWidth <= r.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
}
test("explain why identical counts mask unsafe outcomes", async ({
  page,
}, info) => {
  await page.goto(site + "#handoff");
  await page.getByRole("link", { name: "복구 심사" }).click();
  await expect(page.locator(".period strong")).toHaveText(["44건", "77건"]);
  await expect(page.locator("#handoff-panel")).toBeHidden();
  await inspect(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/gate-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "이관 검증" }).click();
  await expect(page.locator("#recovery-gate-panel")).toBeHidden();
  await expect(page.locator("#handoff-panel")).toBeVisible();
});
test("inspect recovery review via the API", async ({ page }) => {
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
  const response = page.waitForResponse(
    "**/v1/experiments/return-recovery-gate",
  );
  await page.getByRole("button", { name: "복구 심사", exact: true }).click();
  expect((await response).status()).toBe(200);
  await inspect(page);
});
for (const fault of [
  "totals",
  "finding",
  "status",
  "approval",
  "evidence",
  "controls",
  "rejected",
  "release",
]) {
  test("withhold compromised recovery review " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const report = data.return_recovery_gate,
        r = report.runs[0],
        c = r.controls[0];
      if (fault === "totals") r.base.confirmed++;
      else if (fault === "finding") c.assessment.unsafe = 0;
      else if (fault === "status") c.decision.status = "pass";
      else if (fault === "approval") c.decision.reasons.pop();
      else if (fault === "evidence") c.changes[1].after.saved = true;
      else if (fault === "controls") r.controls.reverse();
      else if (fault === "rejected") r.rejected = [];
      else report.release_evidence = true;
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#recovery-gate");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#recovery-gate-panel")).toBeHidden();
  });
}
