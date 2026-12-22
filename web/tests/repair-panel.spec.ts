import { expect, test, type Page } from "@playwright/test";

const demo = "http://127.0.0.1:3192/#repairs";
async function compare(page: Page) {
  const root = page.getByRole("region", { name: "입력 변경 실험" });
  const detail = root.locator(".rp-detail");
  const button = (name: string) =>
    root.getByRole("button", { name, exact: true });
  await expect(root.locator(".rp-action")).toHaveText([
    "독립 평가 차단",
    "독립 평가 차단",
  ]);
  await expect(root.locator(".rp-rate b")).toHaveText(["7 / 7", "5 / 7"]);
  await expect(detail).toContainText("승인 회복 · v7 회귀");
  await expect(detail.getByRole("columnheader")).toHaveText([
    "정책",
    "기대 판단",
    "기존 입력",
    "변경 입력",
  ]);
  const labels = await detail
    .getByRole("columnheader")
    .evaluateAll((nodes) => nodes.map((n) => n.getBoundingClientRect().left));
  const cells = await detail
    .locator(".rp-row")
    .first()
    .locator("th,td")
    .evaluateAll((nodes) => nodes.map((n) => n.getBoundingClientRect().left));
  expect(labels).toEqual(cells);
  await expect(root.locator(".rp-row").last()).toHaveText("v8승인검토승인");
  await button("오승인 2").click();
  await expect(root.locator(".rp-cases button")).toHaveText(["R15", "F72"]);
  await button("F72 입력 비교").press("Enter");
  await expect(detail).toContainText("신규 오승인 · v7·v8 회귀");
  await button("Qwen2.5 1.5B 결과").click();
  await expect(button("오승인 0")).toBeDisabled();
  await expect(detail).toContainText("T01");
  await expect(root.locator(".rp-row").last()).toHaveText("v8검토검토거절");
  await button("승인 회복 5").click();
  await expect(root.locator(".rp-cases button")).toHaveCount(5);
  await button("전체 11").click();
  await button("R10 입력 비교").click();
  await expect(detail).toContainText("승인 누락 지속");
  await expect(root.locator(".rp-cases button")).toHaveCount(11);
  expect(
    await root.evaluate(
      (e) =>
        e.scrollWidth <= e.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}

test("compare the two inputs on the public demo", async ({ page }, info) => {
  const requests: string[] = [];
  page.on("request", (r) => requests.push(r.url()));
  await page.goto(demo);
  await expect(page.getByRole("link", { name: "입력 변경" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/repair-" + info.project.name + ".png",
      fullPage: true,
    });
  await compare(page);
  await page.getByRole("link", { name: "모델 비교" }).click();
  await expect(page.locator(".rp-panel")).toBeHidden();
  await page.getByRole("link", { name: "입력 변경" }).click();
  await expect(page.locator(".rp-detail")).toContainText("승인 누락 지속");
  expect(requests.filter((r) => r.endsWith("evidence.json"))).toHaveLength(1);
  expect(requests.some((r) => r.includes("/v1/"))).toBeFalsy();
});

test("inspect repairs in the model workspace", async ({ page }) => {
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
  await page.getByRole("button", { name: "입력 변경", exact: true }).click();
  await compare(page);
  await page.getByRole("button", { name: "정책별 판정", exact: true }).click();
  await expect(page.locator(".pp-panel")).toBeVisible();
});

test("hide the panel on inconsistent repair evidence", async ({ page }) => {
  await page.route("**/evidence.json", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.policy_repairs.models[0].orders[0].trial.after.case_id = "wrong";
    await route.fulfill({ response, json: data });
  });
  await page.goto(demo);
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.locator(".rp-panel")).toBeHidden();
});
