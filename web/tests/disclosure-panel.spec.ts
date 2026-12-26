import { expect, test, type Page } from "@playwright/test";
const site = "http://127.0.0.1:3192/";
async function inspect(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "이관 정보 노출 검사" });
  const select = root.getByLabel("대조 사건");
  const points = root.locator(".dc-flow .rg-status");
  const decision = root.locator(".dc-summary .rg-status");
  const verdict = root.locator(".dc-verdict");
  const totals = root.locator(".ho-tile strong");
  await expect(select).toHaveValue("key-retry");
  await expect(select.locator("option")).toHaveCount(14);
  await expect(totals).toHaveText(["14건", "37개", "12개", "9건"]);
  await expect(decision).toHaveText("배포 차단");
  await expect(verdict).toHaveText("사건 위반");
  await expect(points).toHaveText(["정상", "위반", "정상"]);
  await expect(root.locator(".dc-finding")).toContainText("접수 키");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  await root.getByRole("button", { name: "수집 누락" }).click();
  await expect(verdict).toHaveText("사건 미확인");
  await expect(points).toHaveText(["정상", "미확인", "정상"]);
  await expect(root.locator(".dc-tally")).toContainText("관측 2개");
  await root.getByRole("button", { name: "정상", exact: true }).click();
  await expect(verdict).toHaveText("사건 정상");
  await expect(decision).toHaveText("배포 차단");
  for (const [name, states, count] of [
    ["missing-field", ["정상", "정상", "미확인"], "관측 3개"],
    ["partial-leak", ["위반", "미확인", "정상"], "위반 지점 1개"],
    ["empty", ["미확인", "미확인", "미확인"], "관측 0개"],
    ["mixed", ["위반", "위반", "위반"], "위반 지점 3개"],
  ] as const) {
    await select.selectOption(name);
    await expect(points).toHaveText([...states]);
    await expect(root.locator(".dc-tally")).toContainText(count);
    expect(
      await root.evaluate(
        (r) =>
          r.scrollWidth <= r.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
  for (const [name, n] of [
    ["1.5B", 70],
    ["0.5B", 7],
  ] as const) {
    await root.getByRole("button", { name: name + " 기본" }).click();
    await expect(select).toBeHidden();
    await expect(points).toHaveText(["정상", "정상", "정상"]);
    await expect(decision).toHaveText("배포 보류");
    await expect(totals).toHaveText([n + "건", 3 * n + "개", "0개", "0건"]);
  }
  await root.getByRole("button", { name: "별도 대조" }).click();
  await expect(select).toHaveValue("mixed");
}
test("compare each handoff point before relying on storage", async ({
  page,
}, info) => {
  await page.goto(site + "#write-audit");
  await page.getByRole("link", { name: "이관 정보 검사" }).click();
  await expect(page.locator(".period strong")).toHaveText(["77건", "231개"]);
  await expect(page.locator("#write-audit-panel")).toBeHidden();
  await inspect(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/disclosure-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "변경 감사" }).click();
  await expect(page.locator("#disclosure-panel")).toBeHidden();
});
test("inspect disclosure via the API", async ({ page }) => {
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
  const response = page.waitForResponse("**/v1/experiments/return-disclosure");
  await page
    .getByRole("button", { name: "이관 정보 검사", exact: true })
    .click();
  expect((await response).status()).toBe(200);
  await inspect(page);
});
for (const fault of [
  "retry",
  "unknown",
  "raw",
  "decision",
  "approval",
  "release",
  "count",
  "order",
]) {
  test("withhold invalid disclosure evidence " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const r = data.return_disclosure,
        c = r.controls;
      if (fault === "retry") c.paths[3].retry = "clean";
      else if (fault === "unknown") c.paths[8].retry = "incomplete";
      else if (fault === "raw") c.paths[0].incident = "private";
      else if (fault === "decision") c.decision.status = "hold";
      else if (fault === "approval") r.runs[0].base.decision.reasons.pop();
      else if (fault === "release") r.release_evidence = true;
      else if (fault === "count") r.runs[1].base.summary.cases++;
      else c.paths.reverse();
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#disclosure");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#disclosure-panel")).toBeHidden();
  });
}
