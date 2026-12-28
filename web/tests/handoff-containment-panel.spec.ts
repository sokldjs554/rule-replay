import { expect, test, type Page } from "@playwright/test";
const site = "http://127.0.0.1:3192/";
const panel = (page: Page) =>
  page.getByRole("region", { name: "5% 카나리 조건부 복구" });

async function checkCycle(page: Page) {
  const root = panel(page);
  await expect(root.locator(".co-step strong")).toHaveText([
    "복구 요청",
    "조건 불일치",
    "5%",
  ]);
  await expect(root.locator(".co-step").nth(1)).toContainText(
    "호출 1회 · 복구 저장 0회",
  );
  await expect(root.locator(".co-step").last()).toContainText(
    "세대 1 · 개정 4",
  );
  await expect(root.locator(".co-explain")).toContainText("덮어쓰기가 차단");
}

test("check all 36 controls and independent final state", async ({
  page,
}, info) => {
  await page.goto(site + "#handoff-attribution");
  await page.getByRole("link", { name: "조건부 복구", exact: true }).click();
  await expect(page.locator("#handoff-attribution-panel")).toBeHidden();
  await expect(page.locator(".period strong")).toHaveText(["36건", "10회"]);
  await checkCycle(page);
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path:
        process.env.RR_CAPTURE + "/containment-" + info.project.name + ".png",
      fullPage: true,
    });
  const root = panel(page);
  const pick = root.getByRole("combobox", { name: "실행 조건" });
  const seen = new Set<string>();
  const totals: Record<string, number> = {};
  for (const [label, count] of [
    ["최초 전환", 18],
    ["장애 관측", 12],
    ["저장 경합", 4],
    ["응답 유실", 2],
  ] as const) {
    await root.getByRole("button", { name: label + " · " + count }).click();
    await expect(pick.locator("option")).toHaveCount(count);
    for (const key of await pick
      .locator("option")
      .evaluateAll((opts) => opts.map((o) => (o as HTMLOptionElement).value))) {
      await pick.selectOption(key);
      seen.add(key);
      const status = await root.locator(".co-step strong").first().innerText();
      totals[status] = (totals[status] ?? 0) + 1;
      await expect(root.locator(".co-explain")).not.toBeEmpty();
      if (status !== "복구 요청")
        await expect(root.locator(".co-step").nth(1)).toContainText(
          "호출 0회 · 복구 저장 0회",
        );
      if (key === "reordered") {
        await expect(root.locator(".co-choice")).toContainText("8 → 7 → 7");
        await expect(root.locator(".co-step").first()).toContainText(
          "구간 8 · 연속 악화",
        );
      }
      if (key === "peer_restore") {
        await expect(root.locator(".co-step strong")).toHaveText([
          "복구 요청",
          "조건 불일치",
          "0%",
        ]);
        await expect(root.locator(".co-step").nth(1)).toContainText(
          "복구 저장 0회",
        );
      }
      expect(
        await root.evaluate(
          (r) =>
            r.scrollWidth <= r.clientWidth &&
            document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBeTruthy();
    }
  }
  expect(seen.size).toBe(36);
  expect(totals).toEqual({
    "복구 요청": 10,
    "담당자 검토": 20,
    "관측 유지": 6,
  });
  await page.getByRole("link", { name: "저장 주체", exact: true }).click();
  await expect(root).toBeHidden();
});

test("lost replies via the read-only API", async ({ page }) => {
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
    "**/v1/experiments/return-handoff-containment",
  );
  await page.getByRole("button", { name: "조건부 복구", exact: true }).click();
  expect((await response).status()).toBe(200);
  await checkCycle(page);
  const root = panel(page);
  await root.getByRole("button", { name: "응답 유실 · 2" }).click();
  await expect(root.locator(".co-step strong")).toHaveText([
    "복구 요청",
    "결과 미확인",
    "0%",
  ]);
  await expect(root.locator(".co-step").nth(1)).toContainText(
    "호출 1회 · 복구 저장 1회",
  );
  await expect(root.locator(".co-step").last()).toContainText(
    "세대 2 · 개정 3",
  );
  await root
    .getByRole("combobox", { name: "실행 조건" })
    .selectOption("lost_rollback");
  await expect(root.locator(".co-step strong")).toHaveText([
    "복구 요청",
    "결과 미확인",
    "5%",
  ]);
  await expect(root.locator(".co-step").nth(1)).toContainText(
    "호출 1회 · 복구 저장 0회",
  );
});

for (const fault of [
  "action",
  "slot",
  "calls",
  "writes",
  "revision",
  "cleared",
  "identity",
  "release",
]) {
  test("withhold modified containment " + fault, async ({ page }) => {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      const report = data.return_handoff_containment,
        rows = report.controls;
      if (fault === "action") rows[1].attempt.plan.action = "restore";
      else if (fault === "slot") rows[24].slots.reverse();
      else if (fault === "calls") rows[35].calls++;
      else if (fault === "writes") rows[32].writes = 1;
      else if (fault === "revision") rows[31].final.revision = 2;
      else if (fault === "cleared") rows[34].cleared = false;
      else if (fault === "identity") rows[0].operation = "private";
      else report.release_evidence = true;
      await route.fulfill({ response, json: data });
    });
    await page.goto(site + "#handoff-containment");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator("#handoff-containment-panel")).toBeHidden();
  });
}
