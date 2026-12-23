import { expect, test, type Page } from "@playwright/test";
const url = "http://127.0.0.1:3192/#residual";
async function compare(page: Page) {
  const panel = page.getByRole("region", { name: "잔여 실패 분석" });
  const numbers = panel.locator(".rs-metrics strong");
  await expect(panel.locator(".rs-bar strong")).toHaveText([
    "29 / 48",
    "44 / 48",
    "46 / 48",
    "34 / 48",
    "45 / 48",
    "46 / 48",
  ]);
  await expect(numbers).toHaveText(["4개", "0개", "0건"]);
  await panel.getByRole("button", { name: "v8만 수정" }).press("Enter");
  await expect(numbers).toHaveText(["2개", "2개", "0건"]);
  await panel.getByRole("button", { name: "두 판본 수정" }).click();
  await expect(numbers).toHaveText(["0개", "4개", "2건"]);
  await expect(panel.locator(".rs-summary")).toContainText("가정");
  await expect(panel.locator(".rs-status")).toHaveText("배포 보류");
  expect(
    await panel.evaluate(
      (r) =>
        r.scrollWidth <= r.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await panel.getByRole("button", { name: "실측" }).click();
  await expect(numbers).toHaveText(["4개", "0개", "0건"]);
}
test("separate observed orders from simulated judgments", async ({
  page,
}, info) => {
  await page.goto(url);
  await expect(page.getByRole("link", { name: "잔여 실패" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await compare(page);
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/residual-" + info.project.name + ".png",
      fullPage: true,
    });
});
test("model comparison shows the same independent audit", async ({ page }) => {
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
  await page.getByRole("button", { name: "잔여 실패", exact: true }).click();
  await compare(page);
});
for (const field of ["observed", "simulated", "authority"]) {
  test("refuse altered residual evidence " + field, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      const d = json.return_residual;
      if (field === "observed") d.observed.remaining = 0;
      else if (field === "simulated") d.simulated.v8_only.repaired_orders++;
      else d.simulated.both.release_evidence = true;
      await route.fulfill({ response, json });
    });
    await page.goto(url);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#residual-panel")).toBeHidden();
  });
}
