import { expect, test, type Page } from "@playwright/test";

const publicDemo = "http://127.0.0.1:3192/";
const panelName = "정책별 생성 모델 비교";
async function checkPanel(page: Page) {
  const panel = page.getByRole("region", { name: panelName });
  await expect(panel.locator(".pp-stat b")).toHaveText([
    "3 / 11",
    "4 / 11",
    "4 / 11",
    "3 / 11",
    "7 / 11",
    "4 / 11",
  ]);
  await expect(panel).toContainText("완전 일치율 차이 0.0%p");
  await expect(panel.getByRole("button")).toHaveCount(11);
  await expect(panel.locator(".pp-marks i")).toHaveCount(44);
  const detail = panel.locator(".pp-detail");
  await expect(panel).toContainText("한 건도 승인하지 않았습니다");
  await expect(detail).toContainText("구매 후 10일");
  await expect(detail).toContainText("변경 미반영");
  await panel.getByRole("button", { name: "T01 판정 보기" }).click();
  await expect(detail).toContainText("적용 검토");
  await expect(detail).toContainText("경과 조항");
  const order = panel.getByRole("button", { name: "R07 판정 보기" });
  await order.press("Enter");
  await expect(detail).toContainText("딱 일주일");
  await expect(order).toHaveAttribute("aria-pressed", "true");
  await expect(detail.locator(".pp-line").last()).toHaveText(
    "1.5B승인검토기존 판단 회귀",
  );
  expect(
    await panel.evaluate((el) => el.scrollWidth <= el.clientWidth),
  ).toBeTruthy();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}

test("compare policy pairs in the model workspace", async ({ page }, info) => {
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
  await checkPanel(page);
  if (process.env.RR_CAPTURE)
    await page.locator(".pp-panel").screenshot({
      path:
        process.env.RR_CAPTURE + "/policy-pairs-" + info.project.name + ".png",
    });
});

test("compare policy pairs on a static demo deep link and return to the ledger", async ({
  page,
}, info) => {
  const requests: string[] = [];
  page.on("request", (r) => requests.push(r.url()));
  await page.goto(publicDemo + "#models");
  await checkPanel(page);
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path:
        process.env.RR_CAPTURE + "/demo-pairs-" + info.project.name + ".png",
      fullPage: true,
    });
  await page.getByRole("link", { name: "실행 기록" }).click();
  await expect(page.locator("#decision")).toHaveText("차단");
  await page.getByRole("link", { name: "모델 비교" }).click();
  await expect(
    page.getByRole("button", { name: "R07 판정 보기" }),
  ).toHaveAttribute("aria-pressed", "true");
  expect(
    requests.every(
      (url) => url.startsWith(publicDemo) && !url.includes("/v1/"),
    ),
  ).toBeTruthy();
  expect(requests.filter((url) => url.endsWith("evidence.json"))).toHaveLength(
    1,
  );
});

test("hide invalid model evidence on the static demo", async ({ page }) => {
  await page.route("**/evidence.json", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.policy_pairs.release_evidence = true;
    await route.fulfill({ response, json: data });
  });
  await page.goto(publicDemo + "#models");
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.locator(".pp-panel")).toBeHidden();
});
