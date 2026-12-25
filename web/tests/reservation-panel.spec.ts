import { expect, test, type Page } from "@playwright/test";
const url = "http://127.0.0.1:3192/#reservation";
async function verify(page: Page, capture?: string) {
  const root = page.getByRole("region", { name: "중복 접수 검증" });
  const metrics = root.locator(".ho-tile strong");
  const select = root.getByLabel("접수 시나리오 선택");
  const states = root.locator(".rv-path strong");
  const statuses = root.locator(".rv-status");
  await expect(metrics).toHaveText(["20건", "20건", "150건", "0건"]);
  await expect(root.locator(".rv-action b")).toHaveText([
    "A 최초 요청",
    "B 경쟁 요청",
    "A 재전송",
  ]);
  await expect(states).toHaveText(Array(3).fill("v2 · A 접수"));
  await expect(statuses).toHaveText(["신규 접수", "검토", "기존 접수 확인"]);
  await expect(root.locator(".rv-write")).toHaveText([
    "변경 1건",
    "변경 0건",
    "변경 0건",
  ]);
  await expect(root.locator(".cr-state")).toHaveText("배포 보류");
  await expect(select.locator("option")).toHaveCount(15);
  if (capture) await page.screenshot({ path: capture, fullPage: true });
  await select.selectOption("b-first");
  await expect(states).toHaveText(Array(3).fill("v2 · B 접수"));
  await expect(root.locator(".rv-action b")).toHaveText([
    "B 최초 요청",
    "A 경쟁 요청",
    "B 재전송",
  ]);
  await root.getByRole("button", { name: "0.5B", exact: true }).press("Enter");
  await expect(select).toHaveValue("b-first");
  await expect(metrics).toHaveText(["2건", "2건", "15건", "0건"]);
  await expect(root.locator(".rv-foot strong")).toHaveText(
    "시도 3회 · 원장 변경 1건",
  );
  for (let i = 2; i < 15; i++) {
    await select.selectOption({ index: i });
    await expect(statuses).toHaveText(["검토"]);
    await expect(states).toHaveText([
      ["v2 · 미접수", "v1 · B 접수", "주문 없음", "v1 · 미접수", "v3 · A 접수"][
        i - 2
      ] ?? "v1 · 미접수",
    ]);
    await expect(root.locator(".rv-foot strong")).toHaveText(
      "시도 1회 · 원장 변경 0건",
    );
  }
  await expect(root.locator(".rv-explain")).toContainText("기한 초과");
  expect(
    await root.evaluate(
      (r) =>
        r.scrollWidth <= r.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}
test("compare competing requests and lost replies on the public site", async ({
  page,
}, info) => {
  await page.goto(url);
  await expect(page.getByRole("link", { name: "중복 방지" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.locator(".period strong")).toHaveText(["165개", "209회"]);
  await verify(
    page,
    process.env.RR_CAPTURE &&
      process.env.RR_CAPTURE + "/reservation-" + info.project.name + ".png",
  );
  await page.getByRole("link", { name: "원장 확인" }).click();
  await expect(page.locator("#reservation-panel")).toBeHidden();
  await expect(page.locator(".period strong")).toHaveText(["재질의", "조회"]);
});
test("inspect reservation results via the API", async ({ page }) => {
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
  await page.getByRole("button", { name: "중복 방지", exact: true }).click();
  await verify(page);
});
for (const field of [
  "release",
  "decision",
  "counts",
  "state",
  "key",
  "writes",
  "status",
  "duplicate",
]) {
  test(
    "reject inconsistent reservation evidence " + field,
    async ({ page }) => {
      await page.route("**/evidence.json", async (route) => {
        const response = await route.fetch();
        const data = await response.json();
        const r = data.return_reservation.runs[1];
        const retry = r.traces[0].steps[2];
        if (field === "release")
          data.return_reservation.release_evidence = true;
        if (field === "decision") r.audit.decision = "stop";
        if (field === "counts") r.audit.review--;
        if (field === "state") retry.after.revision++;
        if (field === "key") retry.request = "B";
        if (field === "writes") retry.writes++;
        if (field === "status") retry.actual = "created";
        if (field === "duplicate") r.traces[2] = r.traces[3];
        await route.fulfill({ response, json: data });
      });
      await page.goto(url);
      await expect(page.getByRole("alert")).toBeVisible();
      await expect(page.locator("#reservation-panel")).toBeHidden();
    },
  );
}
