import { expect, test, type Page } from "@playwright/test";
const site = "http://127.0.0.1:3192/";
const panel = (page: Page) =>
  page.getByRole("region", { name: "종결 근거의 공통 구간" });

async function checkLate(page: Page) {
  const root = panel(page);
  await expect(root.locator(".ho-tile strong")).toHaveText([
    "21",
    "24",
    "10건",
    "1건",
  ]);
  await expect(root.locator(".ct-card b.rg-status")).toHaveText([
    "배포 보류",
    "배포 차단",
  ]);
  await expect(root.locator(".ct-track")).toHaveCount(11);
  await expect(root.locator(".ct-row.ct-outside")).toContainText("24구간 밖");
  const row = root.locator(".ct-track").last();
  const marker = await row.locator(".ct-marker").boundingBox();
  const bar = await row.locator(".ct-bar").boundingBox();
  expect(bar!.width).toBeGreaterThan(0);
  expect(marker!.x).toBeLessThan(bar!.x);
}

test("inspect the seven shared review times", async ({ page }, info) => {
  await page.goto(site + "#handoff-snapshot");
  await page.getByRole("link", { name: "공통 구간", exact: true }).click();
  await expect(page.locator("#handoff-snapshot-panel")).toBeHidden();
  await expect(page.locator(".period strong")).toHaveText(["77건", "11건"]);
  await checkLate(page);
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/cutoff-" + info.project.name + ".png",
      fullPage: true,
    });
  const root = panel(page);
  for (const [label, cut, span, ok, gates, reason] of [
    ["동시 확인", 23, "23", 11, ["보류", "보류"], "유효"],
    ["늦은 심사", 46, "23", 0, ["차단", "차단"], "구간 밖"],
    ["분리 조회", 6, "없음", 0, ["차단", "차단"], "구간 밖"],
    ["조회 지연", 21, "24", 10, ["보류", "차단"], "구간 밖"],
    ["취소 후 복구", 24, "없음", 10, ["차단", "보류"], "표시 변경"],
    ["원장 변경", 23, "없음", 10, ["보류", "차단"], "원장 변경"],
    ["재조회 누락", 23, "없음", 10, ["차단", "보류"], "조회 누락"],
  ] as const) {
    await root.getByRole("button", { name: label, exact: true }).click();
    await expect(root.locator(".ho-tile strong")).toHaveText([
      String(cut),
      span,
      ok + "건",
      11 - ok + "건",
    ]);
    await expect(root.locator(".ct-card b.rg-status")).toHaveText(
      gates.map((g) => "배포 " + g),
    );
    await expect(root.locator(".ct-plot")).toContainText(reason);
    await expect(root.locator(".ct-closed")).toHaveCount(ok);
    await expect(root.locator(".ct-marker")).toHaveCount(11);
    expect(
      await root.evaluate(
        (r) =>
          r.scrollWidth <= r.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
  await page.getByRole("link", { name: "시점 대조", exact: true }).click();
  await expect(root).toBeHidden();
});
test("shared intervals via the read-only API", async ({ page }) => {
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
    "**/v1/experiments/return-handoff-cutoff",
  );
  await page.getByRole("button", { name: "공통 구간", exact: true }).click();
  expect((await response).status()).toBe(200);
  await checkLate(page);
  const root = panel(page);
  await root.getByRole("button", { name: "동시 확인" }).click();
  await expect(root.locator(".ct-closed")).toHaveCount(11);
  await root.getByRole("button", { name: "늦은 심사" }).click();
  await expect(root.locator(".ct-outside")).toHaveCount(11);
});
for (const fault of [
  "cutoff",
  "interval",
  "end",
  "count",
  "reason",
  "raw",
  "gate",
  "release",
]) {
  test("withhold altered review " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const report = data.return_handoff_cutoff,
        group = report.groups[3],
        review = group.reviews[1];
      if (fault === "cutoff") group.cutoff++;
      else if (fault === "interval") group.start = null;
      else if (fault === "end") review.windows[0].end++;
      else if (fault === "count") review.summary.unsupported = 0;
      else if (fault === "reason") review.windows[9].finding.reason = "closed";
      else if (fault === "raw") review.windows[0].incident = "private";
      else if (fault === "gate") review.decision.status = "pass";
      else report.release_evidence = true;
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#handoff-cutoff");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#handoff-cutoff-panel")).toBeHidden();
  });
}
