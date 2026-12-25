import { expect, test, type Page } from "@playwright/test";
const site = "http://127.0.0.1:3192/";
async function inspect(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "시간 초과 접수 재확인" });
  const metrics = root.locator(".ho-tile strong");
  const select = root.getByLabel("재확인 조건 선택");
  const reads = root.locator(".rc-actual strong");
  const reason = root.locator(".rc-verdict code");
  const outcome = root.locator(".rc-verdict b");
  const times = root.locator(".rc-steps strong");
  await expect(metrics).toHaveText(["40건", "20건", "60건", "80건"]);
  await expect(root.locator(".df-controls b")).toHaveText(
    "대조 사례 240건 중 오확정 0건",
  );
  await expect(root.locator(".cr-state")).toHaveText("배포 보류");
  await expect(select.locator("option")).toHaveCount(13);
  await expect(outcome).toHaveText("접수 확정");
  await select.selectOption("late");
  await expect(times).toHaveText(["500 – 5,000 ms", "5,000 ms", "5,001 ms"]);
  await expect(outcome).toHaveText("검토");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  await root.getByRole("button", { name: "0.5B", exact: true }).press("Enter");
  await expect(select).toHaveValue("late");
  await expect(metrics).toHaveText(["4건", "2건", "6건", "8건"]);
  await expect(root.locator(".df-controls b")).toHaveText(
    "대조 사례 24건 중 오확정 0건",
  );
  for (const [index, code] of [
    "matched",
    "too_early",
    "expired",
    "out_of_window",
    "out_of_window",
    "not_primary",
    "wrong_order",
    "missing",
    "unclaimed",
    "other_owner",
    "wrong_version",
    "timeout",
    "locked",
  ].entries()) {
    await select.selectOption({ index });
    await expect(reason).toHaveText(code);
    await expect(outcome).toHaveText(
      index === 0 ? "접수 확정" : index === 1 ? "대기" : "검토",
    );
    await expect(reads).toHaveText(
      index === 1 || index === 2 ? "조회 시도 0회" : "조회 시도 1회",
    );
    expect(
      await root.evaluate(
        (r) =>
          r.scrollWidth <= r.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
}
test("follow a timeout from recovery into the read-only replay", async ({
  page,
}, info) => {
  await page.goto(site + "#reconcile");
  await page.getByRole("link", { name: "시간 초과 재확인" }).click();
  await expect(page.locator(".period strong")).toHaveText(["44건", "66건"]);
  await inspect(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/deferred-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "응답 유실", exact: true }).click();
  await expect(page.locator("#deferred-panel")).toBeHidden();
  await expect(page.locator("#reconcile-panel")).toBeVisible();
  await page.getByRole("link", { name: "중복 방지" }).click();
  await expect(page.locator("#recovery-nav")).toBeHidden();
});
test("review deferred outcomes from the API", async ({ page }) => {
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
  await page
    .getByRole("button", { name: "시간 초과 재확인", exact: true })
    .click();
  await inspect(page);
});
for (const fault of [
  "before",
  "recovered",
  "control_confirms",
  "control_reads",
  "observed",
  "reason",
  "duplicate",
  "release",
]) {
  test("reject altered deferred evidence " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const r = data.return_deferred.runs[0];
      if (fault === "observed") r.checks[3].observed_ms = 5000;
      else if (fault === "reason") r.checks[5].result.reason = "matched";
      else if (fault === "duplicate") r.checks[2] = r.checks[1];
      else if (fault === "release")
        data.return_deferred.release_evidence = true;
      else r[fault]++;
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#deferred");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#deferred-panel")).toBeHidden();
  });
}
