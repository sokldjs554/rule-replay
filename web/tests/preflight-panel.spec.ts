import { expect, test, type Page } from "@playwright/test";
const url = "http://127.0.0.1:3192/#preflight";
async function verify(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "재질의 전 원장 확인" });
  const metrics = root.locator(".ho-tile strong");
  const select = root.getByLabel("신청 시각 선택");
  const reason = root.locator(".pf-detail code");
  await expect(metrics).toHaveText([
    "32 / 32건",
    "10 / 10회",
    "2,437",
    "80 / 80건",
  ]);
  await expect(select).toHaveValue("10");
  await expect(select.locator("option")).toHaveCount(10);
  await select.selectOption("59");
  await expect(root.locator(".pf-flow strong")).toHaveText([
    "거절",
    "조회 1회",
    "승인",
    "입력 243 · 출력 6",
  ]);
  await expect(reason).toHaveText("conflict");
  await expect(root.locator(".pf-detail p")).toContainText("1초 빠릅니다.");
  await expect(root.locator(".cr-state")).toHaveText("배포 보류");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  const buttons = root.locator(".pf-faults button");
  await expect(buttons).toHaveCount(8);
  for (const [index, code] of [
    "missing",
    "timeout",
    "wrong_source",
    "stale",
    "already_open",
    "unconfirmed",
    "conflict",
    "conflict",
  ].entries()) {
    await buttons.nth(index).press("Enter");
    await expect(buttons.nth(index)).toHaveAttribute("aria-pressed", "true");
    await expect(reason).toHaveText(code);
    await expect(root.locator(".pf-review")).toHaveText("검토");
  }
  await expect(root.locator(".pf-detail p")).toContainText("마감 1초 뒤");
  await root.getByRole("button", { name: "기존 접수" }).click();
  await root.getByRole("button", { name: "0.5B", exact: true }).click();
  await expect(metrics).toHaveText(["32 / 32건", "1 / 1회", "249", "8 / 8건"]);
  await expect(select).toBeDisabled();
  await expect(select).toHaveValue("15");
  await expect(reason).toHaveText("already_open");
  await root.getByRole("button", { name: "1.5B", exact: true }).click();
  await expect(select).toBeEnabled();
  expect(
    await root.evaluate(
      (r) =>
        r.scrollWidth <= r.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}
test("inspect the public preflight replay", async ({ page }, info) => {
  await page.goto(url);
  await expect(page.getByRole("link", { name: "원장 확인" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.locator(".period strong")).toHaveText(["재질의", "조회"]);
  await verify(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/preflight-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "모델 교체", exact: true }).click();
  await expect(page.locator("#preflight-panel")).toBeHidden();
  await expect(page.locator(".period strong")).toHaveText(["0.5B", "1.5B"]);
});
test("inspect ledger evidence via the API", async ({ page }) => {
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
  await page.getByRole("button", { name: "원장 확인", exact: true }).click();
  await verify(page);
});
for (const field of [
  "release",
  "decision",
  "tokens",
  "reads",
  "controls",
  "margin",
  "reason",
]) {
  test("hide invalid ledger replay " + field, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const r = data.ledger_preflight.runs[1],
        item = r.retries[1];
      if (field === "release") data.ledger_preflight.release_evidence = true;
      if (field === "decision") r.audit.decision = "stop";
      if (field === "tokens") item.usage.input_tokens--;
      if (field === "reads") item.observed.reads++;
      if (field === "controls") item.controls[0].run.route.outcome = "승인";
      if (field === "margin") item.seconds_before = r.retries[0].seconds_before;
      if (field === "reason") item.controls[2].run.route.reason = "missing";
      await route.fulfill({ response, json: data });
    });
    await page.goto(url);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#preflight-panel")).toBeHidden();
  });
}
