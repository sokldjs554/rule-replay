import { expect, test, type Page } from "@playwright/test";
const site = "http://127.0.0.1:3192/";
async function inspect(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "조건부 종결 검증" });
  const click = (name: string) =>
    root.getByRole("button", { name, exact: true }).click();
  const metrics = root.locator(".ho-tile strong");
  const cards = root.locator(".hc-flow li b");
  const summary = root.locator(".hc-summary");
  const detail = root.locator(".hc-detail");
  await expect(metrics).toHaveText(["0건", "66건", "0건", "11건"]);
  await expect(cards).toHaveText(["3번 완료 기준", "종결 순번 3", "4번 보류"]);
  await expect(summary).toContainText("배포 차단");
  await expect(summary).toContainText("근거 부족 11건");
  await expect(detail).toContainText("재조회 11회");
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  await click("0.5B");
  await expect(summary).toContainText("근거 부족 1건");
  await click("커밋 후 유실");
  await expect(metrics).toHaveText(["1건", "6건", "0건", "0건"]);
  await click("1.5B");
  await expect(metrics).toHaveText(["10건", "60건", "0건", "0건"]);
  await expect(detail).toContainText("재조회 10회");
  await click("전체");
  for (const [name, totals, worker, peer, lookups, head] of [
    ["변경 없음", [11, 66, 0, 0], 11, 0, 0, "3번 완료"],
    ["저장 전 재개", [0, 66, 0, 11], 0, 0, 0, "4번 보류"],
    ["원장 변경", [0, 66, 11, 0], 0, 0, 0, "3번 완료"],
    ["다른 작업자 선처리", [11, 66, 0, 0], 0, 11, 0, "3번 완료"],
    ["커밋 후 유실", [11, 66, 0, 0], 11, 0, 11, "3번 완료"],
    ["롤백 후 유실", [0, 77, 0, 0], 0, 0, 11, "3번 완료"],
    ["유실 후 재개", [0, 66, 0, 11], 11, 0, 11, "4번 보류"],
  ] as const) {
    await click(name);
    await expect(metrics).toHaveText(totals.map((n) => n + "건"));
    await expect(cards).toHaveText([
      "3번 완료 기준",
      worker + peer ? "종결 순번 3" : "종결 표시 없음",
      head,
    ]);
    await expect(summary).toContainText(
      name === "유실 후 재개" ? "배포 차단" : "배포 보류",
    );
    await expect(detail).toContainText("재조회 " + lookups + "회");
    await expect(detail).toContainText(
      "요청 작업자 " + worker + "건 · 다른 작업자 " + peer + "건",
    );
    if (name === "원장 변경")
      await expect(detail).toContainText("원장 버전 +1");
    expect(
      await root.evaluate(
        (r) =>
          r.scrollWidth <= r.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
  await click("기본 이관");
  await expect(metrics).toHaveText(["0건", "77건", "0건", "0건"]);
  await expect(summary).toContainText("배포 보류");
  await expect(detail).toContainText("종결을 요청하지 않았습니다");
  await expect(cards).toHaveCount(0);
}
test("follow a lost closure reply in the public replay", async ({
  page,
}, info) => {
  await page.goto(site + "#handoff-backfill");
  await page.getByRole("link", { name: "조건부 종결", exact: true }).click();
  await expect(page.locator(".period strong")).toHaveText(["77건", "11건"]);
  await expect(page.locator("#handoff-backfill-panel")).toBeHidden();
  await inspect(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/finalize-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "누락 복원" }).click();
  await expect(page.locator("#handoff-finalize-panel")).toBeHidden();
});
test("inspect conditional closure via API", async ({ page }) => {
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
    "**/v1/experiments/return-handoff-finalize",
  );
  await page.getByRole("button", { name: "조건부 종결", exact: true }).click();
  expect((await response).status()).toBe(200);
  await inspect(page);
});
for (const fault of [
  "worker",
  "marker",
  "head",
  "revision",
  "lookup",
  "raw",
  "approval",
  "release",
]) {
  test(
    "withhold inconsistent conditional closure " + fault,
    async ({ page }) => {
      await page.route("**/evidence.json", async (route) => {
        const response = await route.fetch();
        const data = await response.json();
        const report = data.return_handoff_finalize,
          group = report.runs[1].groups[7];
        if (fault === "worker") group.peer_writes++;
        else if (fault === "marker") group.path.closed_at = 4;
        else if (fault === "head") group.path.through = 3;
        else if (fault === "revision") group.path.revision_delta++;
        else if (fault === "lookup") group.lookups--;
        else if (fault === "raw") group.path.incident = "private";
        else if (fault === "approval") group.decision.reasons.pop();
        else report.release_evidence = true;
        await route.fulfill({ response, json: data });
      });
      await page.goto(site + "#handoff-finalize");
      await expect(page.getByRole("alert")).toBeVisible();
      await expect(page.locator("#handoff-finalize-panel")).toBeHidden();
    },
  );
}
