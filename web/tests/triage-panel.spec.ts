import { expect, test, type Page } from "@playwright/test";
const site = "http://127.0.0.1:3192/";
async function inspect(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "조건부 복구와 담당자 이관" });
  const metrics = root.locator(".ho-tile strong");
  const select = root.getByLabel("복구 조건 선택");
  const reads = root.locator(".rc-steps strong");
  const reason = root.locator(".rc-verdict code");
  const outcome = root.locator(".rc-verdict b");
  const actual = root.locator(".rc-actual strong");
  await expect(metrics).toHaveText(["80건", "10건", "10건", "70건"]);
  await expect(root.locator(".cr-state")).toHaveText("배포 보류");
  await expect(select).toHaveValue("in-flight");
  await expect(reads).toHaveText(["0 / 1회", "변경됨", "키·버전 일치"]);
  await expect(outcome).toHaveText("접수 확정");
  await expect(select.locator("option")).toHaveCount(8);
  await select.selectOption("rival-during");
  await expect(reads).toHaveText(["1 / 1회", "미실행", "미실행"]);
  await expect(reason).toHaveText("occupied");
  await root.getByRole("button", { name: "대조 사례" }).click();
  await expect(metrics).toHaveText(["120건", "20건", "50건", "100건"]);
  await expect(select.locator("option")).toHaveCount(12);
  await expect(select).toHaveValue("lost-commit");
  await expect(reads).toHaveText(["0 / 1회", "응답 유실", "키·버전 일치"]);
  await expect(actual).toHaveText("내 접수 확인");
  await select.selectOption("lost-rollback");
  await expect(reads).toHaveText(["0 / 1회", "응답 유실", "미접수"]);
  await expect(actual).toHaveText("내 접수 미확인");
  await expect(outcome).toHaveText("담당자 이관");
  await select.selectOption("read-timeout");
  await expect(outcome).toHaveText("담당자 이관");
  await expect(actual).toHaveText("내 접수 확인");
  await expect(root.locator(".tg-summary b")).toContainText("40건");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  await root.getByRole("button", { name: "0.5B", exact: true }).press("Enter");
  await expect(select).toHaveValue("read-timeout");
  await expect(metrics).toHaveText(["12건", "2건", "5건", "10건"]);
  for (const [index, code] of [
    "locked",
    "matched",
    "occupied",
    "changed",
    "changed",
    "missing",
    "matched",
    "empty",
    "timeout",
    "locked",
    "not_primary",
    "wrong_order",
  ].entries()) {
    await select.selectOption({ index });
    await expect(reason).toHaveText(code);
    await expect(outcome).toHaveText(
      code === "matched" ? "접수 확정" : "담당자 이관",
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
  await expect(select).toHaveValue("rival-during");
  await expect(metrics).toHaveText(["8건", "1건", "1건", "7건"]);
}
test("inspect the transition from timeout checks to recovery and handoff", async ({
  page,
}, info) => {
  await page.goto(site + "#deferred");
  await page.getByRole("link", { name: "복구와 이관" }).click();
  await expect(page.locator(".period strong")).toHaveText(["66건", "77건"]);
  await expect(page.locator("#deferred-panel")).toBeHidden();
  await inspect(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/triage-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "시간 초과 재확인" }).click();
  await expect(page.locator("#triage-panel")).toBeHidden();
  await expect(page.locator("#deferred-panel")).toBeVisible();
});
test("inspect triage via the read-only API", async ({ page }) => {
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
  await page.getByRole("button", { name: "복구와 이관", exact: true }).click();
  await inspect(page);
});
for (const fault of [
  "confirmed",
  "handoffs",
  "saved_in_handoff",
  "false_confirmations",
  "condition",
  "action",
  "saved",
  "calls",
  "release",
]) {
  test("withhold inconsistent triage " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const r = data.return_triage.runs[0],
        t = r.controls.traces[6];
      if (fault === "confirmed") r.confirmed += r.controls.confirmations;
      else if (fault === "condition")
        r.controls.traces[1] = r.controls.traces[2];
      else if (fault === "action") t.result.action = "handoff";
      else if (fault === "calls") t.calls.reverse();
      else if (fault === "saved") t.saved = false;
      else if (fault === "release") data.return_triage.release_evidence = true;
      else r.controls[fault]++;
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#triage");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#triage-panel")).toBeHidden();
  });
}
