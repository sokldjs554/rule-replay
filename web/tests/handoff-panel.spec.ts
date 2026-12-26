import { expect, test, type Page } from "@playwright/test";
const site = "http://127.0.0.1:3192/";
async function inspect(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "이관표와 완료 보고 검증" });
  const metrics = root.locator(".ho-tile strong");
  const counts = root.locator(".hf-counts b");
  const select = root.getByLabel("이관 조건 선택");
  const reason = root.locator(".rc-verdict code");
  const outcome = root.locator(".rc-verdict b");
  const steps = root.locator(".rc-steps strong");
  const actual = root.locator(".rc-actual strong");
  await expect(root.locator(".cr-state")).toHaveText("배포 보류");
  await expect(metrics).toHaveText(["210회", "70건", "70건", "70건"]);
  await expect(counts).toHaveText([
    "완료 0건",
    "대기 70건",
    "불일치 0건",
    "원장 조회 0회",
  ]);
  await expect(select.locator("option")).toHaveCount(7);
  await select.selectOption("unverified");
  await expect(steps).toHaveText(["없음", "미수신", "0회"]);
  await expect(reason).toHaveText("waiting");
  await root.getByRole("button", { name: "대조 사례" }).click();
  await expect(select.locator("option")).toHaveCount(17);
  await expect(counts).toHaveText([
    "완료 10건",
    "대기 30건",
    "불일치 130건",
    "원장 조회 130회",
  ]);
  await expect(reason).toHaveText("empty");
  await expect(actual).toHaveText("내 접수 미확인");
  await select.selectOption("stale");
  await expect(steps).toHaveText(["완료", "불일치", "0회"]);
  await expect(actual).toHaveText("내 접수 확인");
  await expect(outcome).toHaveText("불일치");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  await root.getByRole("button", { name: "0.5B", exact: true }).press("Enter");
  await expect(select).toHaveValue("stale");
  await expect(metrics).toHaveText(["21회", "7건", "7건", "7건"]);
  await expect(counts).toHaveText([
    "완료 1건",
    "대기 3건",
    "불일치 13건",
    "원장 조회 13회",
  ]);
  for (const [index, code] of [
    "empty",
    "matched",
    "wrong_ticket",
    "stale",
    "hold",
    "not_primary",
    "wrong_order",
    "timeout",
    "locked",
    "changed",
    "occupied",
    "occupied",
    "occupied",
    "changed",
    "changed",
    "missing",
    "unverified",
  ].entries()) {
    await select.selectOption({ index });
    await expect(reason).toHaveText(code);
    await expect(outcome).toHaveText(
      code === "matched"
        ? "완료 확인"
        : ["hold", "timeout", "locked"].includes(code)
          ? "대기"
          : "불일치",
    );
    expect(
      await root.evaluate(
        (r) =>
          r.scrollWidth <= r.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
  await root.getByRole("button", { name: "기본 사례" }).click();
  await expect(select).toHaveValue("unverified");
  await expect(counts).toHaveText([
    "완료 0건",
    "대기 7건",
    "불일치 0건",
    "원장 조회 0회",
  ]);
}
test("inspect delivered tickets and audit controls", async ({ page }, info) => {
  await page.goto(site + "#triage");
  await page.getByRole("link", { name: "이관 검증" }).click();
  await expect(page.locator(".period strong")).toHaveText(["231회", "77건"]);
  await expect(page.locator("#triage-panel")).toBeHidden();
  await inspect(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/handoff-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "복구와 이관" }).click();
  await expect(page.locator("#handoff-panel")).toBeHidden();
  await expect(page.locator("#triage-panel")).toBeVisible();
});
test("inspect handoff via API", async ({ page }) => {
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
  await page.getByRole("button", { name: "이관 검증", exact: true }).click();
  await inspect(page);
});
for (const fault of [
  "tickets",
  "puts",
  "conflicts",
  "status",
  "condition",
  "saved",
  "reads",
  "false_resolutions",
  "release",
]) {
  test("withhold inconsistent handoff " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const r = data.return_handoff.runs[0],
        t = r.controls.traces[3];
      if (fault === "status") t.result.status = "resolved";
      else if (fault === "condition") t.condition = "stored";
      else if (fault === "saved") t.saved = false;
      else if (fault === "reads") t.reads++;
      else if (fault === "release") data.return_handoff.release_evidence = true;
      else if (fault === "false_resolutions") r.controls.false_resolutions++;
      else r[fault]++;
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#handoff");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#handoff-panel")).toBeHidden();
  });
}
