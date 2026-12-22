import { expect, test, type Page } from "@playwright/test";

const demo = "http://127.0.0.1:3192/#safeguards";
const panel = (page: Page) =>
  page.getByRole("region", { name: "정책 대조 결과" });
async function check(page: Page) {
  const root = panel(page);
  const button = (name: string) =>
    root.getByRole("button", { name, exact: true });
  await expect(root.locator(".rp-action")).toHaveText([
    "독립 평가 후보",
    "평가 보류",
  ]);
  await expect(root.locator(".sg-metric b")).toHaveText([
    "8 → 11 / 11",
    "2 → 0",
    "7 / 7",
    "8 → 9 / 11",
    "0 → 0",
    "5 / 5",
  ]);
  await expect(button("미해결 0")).toBeDisabled();
  await expect(root.getByRole("columnheader")).toHaveText([
    "정책",
    "기대",
    "기존 입력",
    "변경 입력",
    "대조 후",
  ]);
  await button("F72 대조 보기").press("Enter");
  await expect(root.locator(".sg-detail")).toContainText(
    "259,200초 경과 · 기한 172,800초 이내",
  );
  await expect(root.getByRole("row").last()).toHaveText("v8거절거절승인거절");
  await button("T01 대조 보기").click();
  await expect(root.locator(".sg-detail")).toContainText("소급 적용이 미정");
  await expect(root.getByRole("row").last()).toHaveText("v8검토검토거절검토");
  await button("승인 유지 7").click();
  await expect(root.locator(".rp-cases button")).toHaveCount(7);
  await button("전체 11").click();
  await expect(root.locator(".rp-cases button")).toHaveCount(11);
  await button("F49 대조 보기").click();
  await expect(root.locator(".sg-detail")).toContainText("172,801초 경과");
  await button("Qwen2.5 1.5B 정책 대조").click();
  await expect(button("미해결 2")).toHaveAttribute("aria-pressed", "true");
  await expect(root.locator(".rp-cases button")).toHaveText(["R10", "R08"]);
  await button("R08 대조 보기").click();
  await expect(root.getByRole("row").last()).toHaveText("v8승인거절거절검토");
  await expect(root.locator(".sg-detail")).toContainText("승인 여부는 미해결");
  expect(
    await root.evaluate(
      (r) =>
        r.scrollWidth <= r.clientWidth &&
        document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
}

test("follow a corrected denial and a deferred order offline", async ({
  page,
}, info) => {
  const requests: string[] = [];
  page.on("request", (r) => requests.push(r.url()));
  await page.goto(demo);
  await expect(page.getByRole("link", { name: "정책 대조" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await panel(page).getByRole("button", { name: "T01 대조 보기" }).click();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/safeguard-" + info.project.name + ".png",
      fullPage: true,
    });
  await check(page);
  await page.getByRole("link", { name: "실행 기록" }).click();
  await expect(panel(page)).toBeHidden();
  await page.goBack();
  await expect(
    panel(page).getByRole("button", { name: "R08 대조 보기" }),
  ).toHaveAttribute("aria-pressed", "true");
  expect(requests.filter((r) => r.endsWith("evidence.json"))).toHaveLength(1);
  expect(
    requests.every(
      (r) => r.startsWith("http://127.0.0.1:3192/") && !r.includes("/v1/"),
    ),
  ).toBeTruthy();
});

test("switch between repairs and safeguards in the model workspace", async ({
  page,
}, info) => {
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
  await page.getByRole("button", { name: "정책 대조", exact: true }).click();
  await check(page);
  if (process.env.RR_CAPTURE)
    await panel(page).screenshot({
      path: process.env.RR_CAPTURE + "/app-" + info.project.name + ".png",
    });
  await page.getByRole("button", { name: "입력 변경", exact: true }).click();
  await expect(page.locator(".rp-panel")).toBeVisible();
  await expect(panel(page)).toBeHidden();
});

for (const field of ["release", "unknown-order", "inconsistent-candidate"]) {
  test("hide unverified safeguard evidence " + field, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      if (field === "release") data.policy_safeguards.release_evidence = true;
      else if (field === "unknown-order")
        data.policy_safeguards.models[0].audit.fixed.push("unrelated");
      else data.policy_safeguards.models[1].audit.action = "candidate";
      await route.fulfill({ response, json: data });
    });
    await page.goto(demo);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator(".sg-panel")).toBeHidden();
  });
}
