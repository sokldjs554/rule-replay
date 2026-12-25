import { expect, test, type Page } from "@playwright/test";
const url = "http://127.0.0.1:3192/#reconcile";
async function verify(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "응답 유실 후 접수 복구" });
  const metrics = root.locator(".ho-tile strong");
  const select = root.getByLabel("복구 상황 선택");
  const reads = root.locator(".rc-steps strong");
  const final = root.locator(".rc-actual strong");
  const action = root.locator(".rc-verdict b");
  const reason = root.locator(".rc-verdict code");
  await expect(metrics).toHaveText(["60회", "40건", "100건", "20건"]);
  await expect(select).toHaveValue("verify-timeout");
  await expect(select.locator("option")).toHaveCount(14);
  await expect(reads).toHaveText(["미접수 · v1", "정상 반환", "시간 초과"]);
  await expect(action).toHaveText("검토");
  await expect(final).toHaveText("내 접수 · v2");
  await expect(root.locator(".rc-actual span")).toContainText("1건");
  await expect(root.locator(".cr-state")).toHaveText("배포 보류");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  await select.selectOption("lost-commit");
  await expect(reads).toHaveText(["미접수 · v1", "시간 초과", "내 접수 · v2"]);
  await expect(action).toHaveText("접수 확정");
  await root.getByRole("button", { name: "0.5B", exact: true }).press("Enter");
  await expect(metrics).toHaveText(["6회", "4건", "10건", "2건"]);
  await expect(select).toHaveValue("lost-commit");
  await select.selectOption("lost-rollback");
  await expect(reads).toHaveText(["미접수 · v1", "시간 초과", "미접수 · v1"]);
  await expect(action).toHaveText("검토");
  await expect(reason).toHaveText("exhausted");
  await select.selectOption("rival-during");
  await expect(reads).toHaveText([
    "미접수 · v1",
    "정상 반환",
    "다른 접수 · v2",
  ]);
  await expect(final).toHaveText("다른 접수 · v2");
  await expect(root.locator(".rc-actual span")).toContainText("0건");
  await expect(reason).toHaveText("occupied");
  for (const [i, code] of [
    "matched",
    "matched",
    "matched",
    "exhausted",
    "locked",
    "occupied",
    "occupied",
    "matched",
    "changed",
    "changed",
    "missing",
    "timeout",
    "timeout",
    "unverified",
  ].entries()) {
    await select.selectOption({ index: i });
    await expect(reason).toHaveText(code);
    await expect(action).toHaveText(code === "matched" ? "접수 확정" : "검토");
    expect(
      await root.evaluate(
        (r) =>
          r.scrollWidth <= r.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
  await expect(reads).toHaveText(["미실행", "미실행", "미실행"]);
}
test("inspect the public recovery timeline", async ({ page }, info) => {
  await page.goto(url);
  await expect(page.getByRole("link", { name: "접수 복구" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.locator(".period strong")).toHaveText(["66회", "33건"]);
  await verify(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/reconcile-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "중복 방지" }).click();
  await expect(page.locator("#reconcile-panel")).toBeHidden();
  await expect(page.locator(".period strong")).toHaveText(["165개", "209회"]);
});
test("inspect recovery results via the API", async ({ page }) => {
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
  await page.getByRole("button", { name: "접수 복구", exact: true }).click();
  await verify(page);
});
for (const field of [
  "release",
  "decision",
  "counts",
  "reads",
  "final",
  "writes",
  "reply",
  "duplicate",
]) {
  test("hide inconsistent recovery evidence " + field, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const r = data.return_reconcile.runs[1];
      const t = r.traces[12];
      if (field === "release") data.return_reconcile.release_evidence = true;
      if (field === "decision") t.decision.action = "confirm";
      if (field === "counts") r.saved_in_review--;
      if (field === "reads") t.reads[1] = "mine";
      if (field === "final") t.final = "empty";
      if (field === "writes") t.writes--;
      if (field === "reply") t.reply = "timeout";
      if (field === "duplicate") r.traces[1] = r.traces[2];
      await route.fulfill({ response, json: data });
    });
    await page.goto(url);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#reconcile-panel")).toBeHidden();
  });
}
