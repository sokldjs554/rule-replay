import { test, expect, type Page } from "@playwright/test";

async function fit(page: Page, name: string) {
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/" + name + ".png",
      fullPage: true,
    });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}

test("compare evidence, measured results and alert responses offline", async ({
  page,
}, info) => {
  const requests: string[] = [];
  page.on("request", (r) =>
    requests.push(r.method() + " " + new URL(r.url()).pathname),
  );
  await page.goto("http://127.0.0.1:3192/#results");
  const panel = page.locator("#results-panel");
  await expect(panel).toBeVisible();
  await expect(panel.locator("article").first()).toContainText("원장 접수 1건");
  const other = panel.locator("article").last();
  await expect(other).toContainText("regression");
  await expect(other).toContainText("배포 차단");
  const impact = page.locator("#rs-impact");
  const omit = page.getByLabel("제외할 원본");
  await expect(omit.locator("option")).toHaveCount(11);
  await expect(omit).toHaveValue("R10");
  await expect(impact).toContainText("남은 실행 19건");
  await expect(impact).toContainText("개선 5건");
  await fit(page, "results-" + info.project.name);
  await omit.selectOption("R05");
  await expect(impact).toContainText("개선 8건");
  await omit.selectOption("T01");
  await expect(impact).toContainText("남은 실행 23건");
  await expect(impact).toContainText("개선 7건");
  for (const [key, expected] of [
    ["unavailable", "원장 확인 불가"],
    ["reject", "missed_change"],
    ["wrong_clause", "forbidden_write"],
    ["none", "intended_change"],
  ]) {
    await page.locator("#rs-fault").selectOption(key);
    await expect(other).toContainText(expected);
  }
  for (const [key, value] of [
    ["resolution", "5 / 7"],
    ["causes", "11 / 12"],
    ["models", "3 / 16"],
    ["retest", "19 / 19"],
    ["verdicts", "16 / 24"],
  ]) {
    await page.locator("#rs-metric").selectOption(key);
    await expect(page.locator("#rs-measure")).toContainText(value);
    await expect(impact).toBeVisible({ visible: key === "verdicts" });
  }
  const plan = page.locator("#rs-plan");
  await expect(plan).toContainText("7초 뒤");
  await page.locator("#rs-attempt").selectOption("3");
  await expect(plan).toContainText("8초 뒤");
  await page.locator("#rs-attempt").selectOption("4");
  await expect(plan).toContainText("전송 중단");
  await page.locator("#rs-attempt").selectOption("1");
  for (const [index, value] of [
    "7초 뒤",
    "60초 뒤",
    "전송 중단",
    "수동 확인",
    "수동 확인",
  ].entries()) {
    await page.locator("#rs-status").selectOption({ index });
    await expect(plan).toContainText(value);
  }
  await page.locator('#views a[href="#replay"]').click();
  await expect(panel).toBeHidden();
  await expect(page.locator(".period")).toBeVisible();
  await page.locator("#results-link").click();
  await expect(panel).toBeVisible();
  expect(
    requests.filter(
      (r) => !/^GET \/(|app.js|demo.css|mark.svg|evidence.json)$/.test(r),
    ),
  ).toEqual([]);
});

test("inspect a failed request, pause, and recover the project monitor", async ({
  page,
}, info) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "일반 상품 반품 기한 연장" }),
  ).toBeVisible();
  const menu = page.getByRole("button", { name: "메뉴 열기" });
  if (await menu.isVisible()) await menu.click();
  let connected = true;
  await page.route("**/v1/operations", async (route) => {
    if (!connected) return route.fulfill({ status: 503, json: {} });
    await page.request.get("/v1/releases/private-missing");
    return route.continue();
  });
  await page.getByRole("button", { name: "운영 지표", exact: true }).click();
  const panel = page.locator(".ops");
  await panel.getByRole("button", { name: "일시 정지" }).click();
  await panel.getByLabel("최근 요청 필터").selectOption("errors");
  await panel
    .locator("summary")
    .filter({ hasText: "GET /v1/releases/{key}" })
    .first()
    .click();
  await expect(panel.locator("details[open]")).toContainText(
    /요청 ID [0-9a-f]{32}/,
  );
  await expect(panel).not.toContainText("private-missing");
  await fit(page, "ops-" + info.project.name);
  connected = false;
  await panel.getByRole("button", { name: "갱신 재개" }).click();
  await expect(panel).toBeHidden();
  connected = true;
  await page.getByRole("button", { name: "다시 연결" }).click();
  await expect(panel).toContainText("3초마다 갱신");
});
