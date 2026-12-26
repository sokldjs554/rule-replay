import { expect, test, type Page } from "@playwright/test";
const site = "http://127.0.0.1:3192/";
async function inspect(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "이관 종결 검증" });
  const select = root.getByLabel("이관 사유");
  const decision = root.locator(".hc-summary .rg-status");
  const totals = root.locator(".ho-tile strong");
  const flow = root.locator(".hc-flow li b");
  const click = (name: string) =>
    root.getByRole("button", { name, exact: true }).click();
  await expect(select).toHaveValue("lost-rollback");
  await expect(select.locator("option")).toHaveCount(7);
  await expect(totals).toHaveText(["0건", "77건", "0건", "0건"]);
  await expect(decision).toHaveText("배포 차단");
  await expect(root.locator(".hc-summary")).toContainText("근거 부족 11건");
  await expect(flow).toHaveText([
    "순번 2 · 보류",
    "순번 1 · 완료",
    "순번 1 · 완료",
  ]);
  await expect(root.locator(".hc-tag")).toHaveText([
    "최신 순번",
    "이전 순번",
    "중복",
  ]);
  await expect(root.locator(".rg-filter")).toContainText("원장 조회 0회");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  await click("추가 저장");
  await expect(totals).toHaveText(["11건", "66건", "0건", "0건"]);
  await expect(decision).toHaveText("배포 보류");
  await expect(root.locator(".rg-filter")).toContainText("원장 조회 1회");
  await expect(flow).toHaveText([
    "순번 2 · 완료",
    "순번 1 · 보류",
    "순번 2 · 완료",
  ]);
  await click("0.5B");
  await expect(totals).toHaveText(["1건", "6건", "0건", "0건"]);
  await click("1.5B");
  await expect(totals).toHaveText(["10건", "60건", "0건", "0건"]);
  await click("전체");
  for (const [name, counts, gate, verdict] of [
    ["순번 누락", [0, 66, 0, 11], "보류", "미확인"],
    ["보고 충돌", [0, 66, 11, 0], "보류", "이의 있음"],
    ["기본 이관", [0, 77, 0, 0], "보류", "대기"],
    ["저장 없이 완료", [0, 0, 77, 0], "차단", "이의 있음"],
  ] as const) {
    await click(name);
    await expect(totals).toHaveText(counts.map((n) => n + "건"));
    await expect(decision).toHaveText("배포 " + gate);
    await expect(root.locator(".hc-detail .rg-status")).toHaveText(
      "판정 " + verdict,
    );
    expect(
      await root.evaluate(
        (r) =>
          r.scrollWidth <= r.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
  await select.selectOption("unverified");
  await expect(root.locator(".hc-reason")).toContainText("주문 승인");
  await expect(root.locator(".rg-filter")).toContainText("원장 조회 0회");
  await select.selectOption("rival-first");
  await expect(root.locator(".hc-reason")).toContainText("다른 요청");
  await expect(root.locator(".rg-filter")).toContainText("원장 조회 1회");
}
test("compare reopened and delayed completion on the same ledger", async ({
  page,
}, info) => {
  await page.goto(site + "#disclosure");
  await page.getByRole("link", { name: "이관 종결" }).click();
  await expect(page.locator(".period strong")).toHaveText(["77건", "11건"]);
  await expect(page.locator("#disclosure-panel")).toBeHidden();
  await inspect(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/closure-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "이관 정보 검사" }).click();
  await expect(page.locator("#handoff-closure-panel")).toBeHidden();
});
test("inspect handoff closure via the API", async ({ page }) => {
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
    "**/v1/experiments/return-handoff-closure",
  );
  await page.getByRole("button", { name: "이관 종결", exact: true }).click();
  expect((await response).status()).toBe(200);
  await inspect(page);
});
for (const fault of [
  "order",
  "reads",
  "claim",
  "missing",
  "approval",
  "raw",
  "release",
  "count",
]) {
  test("withhold inconsistent closure data " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const r = data.return_handoff_closure,
        g = r.runs[1].groups[2],
        p = g.paths[0];
      if (fault === "order") p.deliveries.reverse();
      else if (fault === "reads") p.reads++;
      else if (fault === "claim") p.claimed = false;
      else if (fault === "missing") g.paths.pop();
      else if (fault === "approval") g.decision.reasons.pop();
      else if (fault === "raw") p.incident = "private";
      else if (fault === "release") r.release_evidence = true;
      else r.runs[0].groups[0].summary.pending++;
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#handoff-closure");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#handoff-closure-panel")).toBeHidden();
  });
}
