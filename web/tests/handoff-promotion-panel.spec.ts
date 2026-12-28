import { expect, test, type Page } from "@playwright/test";

const site = "http://127.0.0.1:3192/";
const panel = (page: Page) =>
  page.getByRole("region", { name: "5% 카나리 전환 검증" });

async function checkLost(page: Page) {
  const root = panel(page);
  await expect(root.locator(".pm-state strong")).toHaveText(["5%", "0%"]);
  await expect(root.locator(".pm-details dd")).toHaveText([
    "1회",
    "결과 미확인",
    "1회",
    "1회",
    "결과 미확인",
    "0회",
  ]);
  await expect(root.locator(".rg-status")).toHaveText([
    "심사 통과",
    "심사 통과",
  ]);
}

test("separate worker attempts from independently read state", async ({
  page,
}, info) => {
  await page.goto(site + "#handoff-cutoff");
  await page.getByRole("link", { name: "전환 검증", exact: true }).click();
  await expect(page.locator("#handoff-cutoff-panel")).toBeHidden();
  await expect(page.locator(".period strong")).toHaveText(["14건", "12건"]);
  await expect(page.locator(".period path")).toBeHidden();
  await checkLost(page);
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/promotion-" + info.project.name + ".png",
      fullPage: true,
    });
  const root = panel(page);
  for (const [name, n] of [
    ["저장 시점", 4],
    ["승인 조건", 6],
    ["기존 명단", 14],
    ["응답 유실", 2],
  ] as const) {
    await root.getByRole("button", { name, exact: true }).click();
    await expect(root.locator(".pm-card")).toHaveCount(n);
    if (name === "저장 시점") {
      await expect(root.locator(".pm-state strong")).toHaveText([
        "5%",
        "0%",
        "0%",
        "5%",
      ]);
      await expect(root.locator(".pm-card").last().locator("dd")).toHaveText([
        "1회",
        "조건 불일치",
        "0회",
      ]);
    }
    if (name === "승인 조건")
      await expect(root.locator(".rg-status")).toHaveText([
        "심사 보류",
        "심사 차단",
        "심사 차단",
        "심사 만료",
        "심사 차단",
        "심사 차단",
      ]);
    if (name === "기존 명단") {
      await expect(root.locator(".rg-hold")).toHaveCount(6);
      await expect(root.locator(".rg-block")).toHaveCount(8);
      await expect(root.getByText("요청 안 함")).toHaveCount(14);
    }
    expect(
      await root.evaluate(
        (r) =>
          r.scrollWidth <= r.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
  await checkLost(page);
  await page.getByRole("link", { name: "공통 구간", exact: true }).click();
  await expect(root).toBeHidden();
  await expect(page.locator(".period path")).toBeVisible();
});

test("one-shot promotion via read-only API", async ({ page }) => {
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
    "**/v1/experiments/return-handoff-promotion",
  );
  await page.getByRole("button", { name: "전환 검증", exact: true }).click();
  expect((await response).status()).toBe(200);
  await checkLost(page);
});

for (const fault of [
  "status",
  "mix",
  "writes",
  "retry",
  "percent",
  "private",
  "release",
]) {
  test("withhold changed promotion " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const report = data.return_handoff_promotion;
      if (fault === "status") report.observed[0].decision.status = "pass";
      else if (fault === "mix") report.observed[0] = report.controls[6];
      else if (fault === "writes") report.controls[9].writes = 1;
      else if (fault === "retry") report.controls[10].calls++;
      else if (fault === "percent") report.controls[11].percent = 5;
      else if (fault === "private") report.controls[0].reviewer = "private";
      else report.release_evidence = true;
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#handoff-promotion");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#handoff-promotion-panel")).toBeHidden();
  });
}
