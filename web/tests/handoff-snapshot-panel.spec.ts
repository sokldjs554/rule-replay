import { expect, test, type Page } from "@playwright/test";
const site = "http://127.0.0.1:3192/";
async function inspect(page: Page, capture?: string) {
  const root = page.getByRole("region", {
    name: "이관표와 주문 원장 시점 대조",
  });
  const click = (name: string) =>
    root.getByRole("button", { name, exact: true }).click();
  const cards = root.locator(".hc-flow li b");
  const metrics = root.locator(".ho-tile strong");
  const summary = root.locator(".hc-summary");
  const detail = root.locator(".hc-detail");
  await expect(cards).toHaveText([
    "변경 번호 1",
    "버전 일치",
    "변경 번호 3",
    "버전 +1",
    "변경 번호 3",
  ]);
  await expect(summary).toContainText("근거 부족 11건");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  await click("0.5B");
  await expect(detail).toContainText("이관표 3회 · 원장 2회");
  await expect(metrics).toHaveText(["0건", "6건", "1건", "0건"]);
  await click("1.5B");
  await expect(detail).toContainText("이관표 30회 · 원장 20회");
  await expect(summary).toContainText("근거 부족 10건");
  await click("전체");
  for (const [label, counts, reads, block] of [
    ["종결 유지", [11, 66, 0, 0], 3, false],
    ["미종결", [0, 77, 0, 0], 3, false],
    ["재조회 후 종결", [11, 66, 0, 0], 5, false],
    ["새 보류 보고", [0, 66, 0, 11], 5, false],
    ["취소 후 복구", [0, 66, 11, 0], 5, true],
    ["연속 변경", [0, 66, 0, 11], 5, true],
    ["이전 표시 잔존", [0, 66, 0, 11], 3, true],
    ["기본 이관", [0, 77, 0, 0], 0, false],
  ] as const) {
    await click(label);
    await expect(metrics).toHaveText(counts.map((n) => n + "건"));
    await expect(cards).toHaveCount(reads);
    await expect(summary).toContainText(block ? "배포 차단" : "배포 보류");
    await expect(summary).toContainText("근거 부족 " + (block ? 11 : 0) + "건");
    if (reads)
      await expect(detail).toContainText(
        reads === 5 ? "이관표 33회 · 원장 22회" : "이관표 22회 · 원장 11회",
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
test("read a changing closure across stores", async ({ page }, info) => {
  await page.goto(site + "#handoff-finalize");
  await page.getByRole("link", { name: "시점 대조", exact: true }).click();
  await expect(page.locator(".period strong")).toHaveText(["77건", "11건"]);
  await expect(page.locator("#handoff-finalize-panel")).toBeHidden();
  await inspect(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/snapshot-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "조건부 종결", exact: true }).click();
  await expect(page.locator("#handoff-snapshot-panel")).toBeHidden();
});
test("inspect cross-store snapshots via API", async ({ page }) => {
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
    "**/v1/experiments/return-handoff-snapshot",
  );
  await page.getByRole("button", { name: "시점 대조", exact: true }).click();
  expect((await response).status()).toBe(200);
  await inspect(page);
});
for (const fault of [
  "stamp",
  "through",
  "marker",
  "revision",
  "read",
  "raw",
  "gate",
  "release",
]) {
  test("reject altered cross-store evidence " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const report = data.return_handoff_snapshot,
        group = report.runs[1].groups[5];
      if (fault === "stamp") group.path.stamps[1] = 1;
      else if (fault === "through") group.path.through[2] = 4;
      else if (fault === "marker") group.path.closed_at[1] = null;
      else if (fault === "revision") group.path.revision_deltas.pop();
      else if (fault === "read") group.order_reads--;
      else if (fault === "raw") group.path.binding = "private";
      else if (fault === "gate") group.decision.status = "hold";
      else report.release_evidence = true;
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#handoff-snapshot");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#handoff-snapshot-panel")).toBeHidden();
  });
}
