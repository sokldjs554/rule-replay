import { expect, test, type Page } from "@playwright/test";
const site = "http://127.0.0.1:3192/";
async function inspect(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "누락 보고 복원" });
  const click = (name: string) =>
    root.getByRole("button", { name, exact: true }).click();
  const metrics = root.locator(".ho-tile strong");
  const cards = root.locator(".hc-flow li b");
  const gate = root.locator(".hc-summary .rg-status");
  const detail = root.locator(".hc-detail");
  await expect(metrics).toHaveText(["0건", "66건", "0건", "11건"]);
  await expect(cards).toHaveText(["3번 완료 · 1번 보류", "2번 보류", "3 → 4"]);
  await expect(gate).toHaveText("배포 차단");
  await expect(detail).toContainText("원장 조회 0회");
  await expect(detail).toContainText("원본 조회 11회");
  await expect(root.locator(".hc-summary")).toContainText("근거 부족 11건");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  await click("0.5B");
  await expect(metrics).toHaveText(["0건", "6건", "0건", "1건"]);
  await click("원본 유지");
  await expect(metrics).toHaveText(["1건", "6건", "0건", "0건"]);
  await expect(detail).toContainText("원장 조회 1회");
  await click("1.5B");
  await expect(metrics).toHaveText(["10건", "60건", "0건", "0건"]);
  await expect(detail).toContainText("원본 조회 10회");
  await click("전체");
  for (const [name, counts, gateText, head, reads, verdict] of [
    ["원본 유지", [11, 66, 0, 0], "보류", "3 → 3", 11, "해결"],
    ["원본에도 없음", [0, 66, 0, 11], "보류", "3 → 3", 0, "미확인"],
    ["보류 복원", [0, 77, 0, 0], "보류", "2 → 2", 0, "대기"],
    ["접수 없음", [0, 66, 11, 0], "차단", "3 → 3", 11, "이의 있음"],
    ["기본 이관", [0, 77, 0, 0], "보류", "변경 확인 불필요", 0, "대기"],
    ["새 보고 도착", [0, 66, 0, 11], "차단", "3 → 4", 0, "미확인"],
  ] as const) {
    await click(name);
    await expect(metrics).toHaveText(counts.map((n) => n + "건"));
    await expect(cards.last()).toHaveText(head);
    await expect(gate).toHaveText("배포 " + gateText);
    await expect(detail).toContainText("판정 " + verdict);
    await expect(detail).toContainText("원장 조회 " + reads + "회");
    await expect(detail).toContainText(
      "원본 조회 " + (name === "기본 이관" ? 0 : 11) + "회",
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
test("compare source and ledger evidence on the static site", async ({
  page,
}, info) => {
  await page.goto(site + "#handoff-closure");
  await page.getByRole("link", { name: "누락 복원" }).click();
  await expect(page.locator(".period strong")).toHaveText(["77건", "11건"]);
  await expect(page.locator("#handoff-closure-panel")).toBeHidden();
  await inspect(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/backfill-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "이관 종결" }).click();
  await expect(page.locator("#handoff-backfill-panel")).toBeHidden();
});
test("inspect report recovery via API", async ({ page }) => {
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
    "**/v1/experiments/return-handoff-backfill",
  );
  await page.getByRole("button", { name: "누락 복원", exact: true }).click();
  expect((await response).status()).toBe(200);
  await inspect(page);
});
for (const fault of [
  "request",
  "latest",
  "raw",
  "reads",
  "claim",
  "approval",
  "release",
  "count",
]) {
  test("withhold inconsistent backfill evidence " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const r = data.return_handoff_backfill,
        g = r.runs[1].groups[2],
        t = g.trace;
      if (fault === "request") t.requested.push(3);
      else if (fault === "latest") t.source_through = 3;
      else if (fault === "raw") t.incident = "private";
      else if (fault === "reads") g.reads++;
      else if (fault === "claim") t.claimed = false;
      else if (fault === "approval") g.decision.reasons.pop();
      else if (fault === "release") r.release_evidence = true;
      else r.runs[0].groups[0].summary.resolved++;
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#handoff-backfill");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#handoff-backfill-panel")).toBeHidden();
  });
}
