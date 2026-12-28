import { expect, test, type Page } from "@playwright/test";

const site = "http://127.0.0.1:3192/";
const panel = (page: Page) =>
  page.getByRole("region", { name: "전환 저장 주체 대조" });

async function checkPair(page: Page) {
  const root = panel(page);
  await expect(root.locator(".rg-status")).toHaveText([
    "최초 작업자",
    "다른 작업자",
  ]);
  await expect(root.locator(".pm-state strong")).toHaveText(["5%", "5%"]);
  await expect(root.locator(".pm-state .ho-muted")).toHaveText([
    "최초 작업자 저장 1회",
    "최초 작업자 저장 0회",
  ]);
}

test("inspect the original revision across all 18 schedules", async ({
  page,
}, info) => {
  await page.goto(site + "#handoff-promotion");
  await page.getByRole("link", { name: "저장 주체", exact: true }).click();
  await expect(page.locator("#handoff-promotion-panel")).toBeHidden();
  await expect(page.locator(".period strong")).toHaveText(["18건", "7건"]);
  await checkPair(page);
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path:
        process.env.RR_CAPTURE + "/attribution-" + info.project.name + ".png",
      fullPage: true,
    });
  const root = panel(page);
  const select = root.getByRole("combobox", { name: "사례 B" });
  await expect(select.locator("option")).toHaveCount(18);
  const totals: Record<string, number> = {};
  for (const key of await select
    .locator("option")
    .evaluateAll((options) =>
      options.map((o) => (o as HTMLOptionElement).value),
    )) {
    await select.selectOption(key);
    const label = await root.locator(".rg-status").last().innerText();
    totals[label] = (totals[label] ?? 0) + 1;
    await expect(root.locator(".rg-status").first()).toHaveText("최초 작업자");
    expect(
      await root.evaluate(
        (r) =>
          r.scrollWidth <= r.clientWidth &&
          document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
  expect(totals).toEqual({
    "최초 작업자": 4,
    "다른 작업자": 3,
    "근거 부족": 7,
    "기록 모순": 4,
  });
  await root.getByRole("button", { name: "이후 변경" }).click();
  await expect(root.locator(".pm-state b")).toHaveText([
    "DB 실측 · 개정 2",
    "DB 실측 · 개정 4",
  ]);
  await expect(root.locator(".pm-state strong")).toHaveText(["5%", "5%"]);
  await root.getByRole("button", { name: "기록 부재" }).click();
  await expect(root.locator(".rg-status")).toHaveText([
    "근거 부족",
    "근거 부족",
  ]);
  await root.getByRole("button", { name: "조회 오류" }).click();
  await expect(root.locator(".pm-details dd")).toHaveText([
    "기준 DB",
    "개정 2 · 0%",
    "있음",
    "응답 없음",
    "미확인",
    "미확인",
  ]);
  await expect(root.locator(".pm-state strong")).toHaveText(["5%", "5%"]);
  await expect(root.locator(".rg-status")).toHaveText([
    "기록 모순",
    "근거 부족",
  ]);
  await page.getByRole("link", { name: "전환 검증", exact: true }).click();
  await expect(root).toBeHidden();
});

test("use the attribution API in the app", async ({ page }) => {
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
    "**/v1/experiments/return-handoff-attribution",
  );
  await page.getByRole("button", { name: "저장 주체", exact: true }).click();
  expect((await response).status()).toBe(200);
  await checkPair(page);
  const root = panel(page);
  await root.getByRole("combobox", { name: "사례 A" }).selectOption("replica");
  await expect(root.locator(".rg-status")).toHaveText([
    "근거 부족",
    "다른 작업자",
  ]);
  await expect(root.locator("button[aria-pressed=true]")).toHaveCount(0);
});

for (const fault of [
  "writer",
  "reason",
  "receipt",
  "missing",
  "writes",
  "stored",
  "identity",
  "release",
]) {
  test("withhold altered attribution " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const report = data.return_handoff_attribution,
        rows = report.controls;
      if (fault === "writer") rows[1].attribution.writer = "self";
      else if (fault === "reason") rows[6].attribution.reason = "current";
      else if (fault === "receipt") rows[8].observed.has_receipt = true;
      else if (fault === "missing") rows[15].observed = rows[0].observed;
      else if (fault === "writes") rows[1].writes = 1;
      else if (fault === "stored") rows[14].stored.percent = 0;
      else if (fault === "identity") rows[0].operation = "private";
      else report.release_evidence = true;
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#handoff-attribution");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#handoff-attribution-panel")).toBeHidden();
  });
}
