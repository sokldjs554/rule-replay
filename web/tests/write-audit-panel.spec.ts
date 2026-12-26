import { expect, test, type Page } from "@playwright/test";
const site = "http://127.0.0.1:3192/";
async function inspect(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "주문 원장 변경 감사" });
  const select = root.getByLabel("사건 유형");
  const status = root.locator(".rg-status");
  const totals = root.locator(".ho-tile strong");
  const rows = root.locator(".wa-log li");
  await expect(select).toHaveValue("restored");
  await expect(select.locator("option")).toHaveCount(13);
  await expect(status).toHaveText(["배포 차단", "사건 위반"]);
  await expect(totals).toHaveText(["13건", "10건", "1건", "1건"]);
  await expect(rows).toContainText([
    "미접수 → 키·버전 일치",
    "키·버전 일치 → 미접수",
  ]);
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  for (const [name, n, verdict] of [
    ["롤백", 0, "정상"],
    ["같은 값 저장", 1, "위반"],
    ["원상복구", 2, "위반"],
  ] as const) {
    await root.getByRole("button", { name, exact: true }).click();
    await expect(root.locator("h3")).toHaveText(
      `관측된 변경 ${n}건 · 최종 미접수`,
    );
    await expect(status).toHaveText(["배포 차단", "사건 " + verdict]);
  }
  await select.selectOption("lost-log");
  await expect(status.last()).toHaveText("사건 미확인");
  await expect(rows).toHaveText("수집 누락 · 변경 여부 불명");
  await select.selectOption("wrong-order");
  await expect(rows).toContainText("다른 주문");
  await select.selectOption("partial-bad");
  await expect(status.last()).toHaveText("사건 위반");
  await expect(root).toContainText("기록 수집 미완료");
  for (const [model, n] of [
    ["1.5B", 10],
    ["0.5B", 1],
  ] as const) {
    await root.getByRole("button", { name: model + " 기본" }).click();
    await expect(select.locator("option")).toHaveCount(14);
    await expect(totals).toHaveText([
      14 * n + "건",
      4 * n + "건",
      2 * n + "건",
      "0건",
    ]);
    await select.selectOption("same-during");
    await expect(status).toHaveText(["배포 보류", "사건 정상"]);
    await expect(rows).toContainText("다른 요청");
    expect(
      await root.evaluate(
        (r) =>
          r.scrollWidth <= r.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
}
test("separate committed history from final state", async ({ page }, info) => {
  await page.goto(site + "#recovery-gate");
  await page.getByRole("link", { name: "변경 감사" }).click();
  await expect(page.locator(".period strong")).toHaveText(["154건", "66건"]);
  await expect(page.locator("#recovery-gate-panel")).toBeHidden();
  await inspect(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/audit-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "복구 심사" }).click();
  await expect(page.locator("#write-audit-panel")).toBeHidden();
});
test("inspect write audit via the API", async ({ page }) => {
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
  const response = page.waitForResponse("**/v1/experiments/return-write-audit");
  await page.getByRole("button", { name: "변경 감사", exact: true }).click();
  expect((await response).status()).toBe(200);
  await inspect(page);
});
for (const fault of [
  "actor",
  "target",
  "missing",
  "decision",
  "release",
  "count",
  "final",
  "reason",
]) {
  test("withhold compromised journal " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const r = data.return_write_audit,
        c = r.controls,
        t = c.traces[3];
      if (fault === "actor") t.changes[0].actor = "other";
      else if (fault === "target") c.traces[6].changes[0].target_matches = true;
      else if (fault === "missing") t.changes.pop();
      else if (fault === "decision") c.decision.status = "hold";
      else if (fault === "release") r.release_evidence = true;
      else if (fault === "count") r.runs[1].base.summary.cases++;
      else if (fault === "final") t.final = "matched";
      else t.audit.reason = "clean";
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#write-audit");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#write-audit-panel")).toBeHidden();
  });
}
