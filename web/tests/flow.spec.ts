import { expect, test, type Page } from "@playwright/test";

async function navigate(page: Page, label: string) {
  const hamburger = page.getByRole("button", { name: "메뉴 열기" });
  if (await hamburger.isVisible()) await hamburger.click();
  await page.getByRole("navigation").getByText(label, { exact: true }).click();
}

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "일반 상품 반품 기한 연장" }),
  ).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
});

test("explore linked cases and independent evidence", async ({
  page,
}, info) => {
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/" + info.project.name + ".png",
      fullPage: true,
    });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await page.getByRole("button", { name: /유지 조항/ }).click();
  await expect(page.getByText(/신선식품 품질 문제는/)).toBeVisible();
  await page.getByRole("button", { name: /영향 지도 보기/ }).click();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/map-" + info.project.name + ".png",
      fullPage: true,
    });
  await page.getByRole("button", { name: /보호 대상 · 3/ }).click();
  await expect(page.locator(".caserow")).toHaveCount(3);
  await page.getByRole("button", { name: /72시간/ }).click();
  await expect(page.getByRole("dialog")).toContainText("접수 기록 0건");
  await page.getByRole("button", { name: "닫기" }).click();
  await navigate(page, "정답표");
  await page.getByRole("searchbox").fill("R10");
  await expect(page.locator(".caserow")).toHaveCount(1);
  await page.locator(".caserow").click();
  await expect(page.getByRole("dialog")).toContainText("거절 → 승인");
});

test("preview custom policy without labels and restore", async ({ page }) => {
  await page.getByRole("button", { name: "정책 편집" }).click();
  const area = page.getByRole("textbox", { name: "후보 정책 원문" });
  await area.fill((await area.inputValue()).replace("14일", "9일"));
  await page.getByRole("button", { name: "변경 분석" }).click();
  await expect(page.locator(".plus")).toContainText("9일");
  await expect(page.locator(".caserow").first()).not.toContainText("승인");
  await navigate(page, "정답표");
  await expect(page.getByText("연결된 정답표 없음")).toBeVisible();
  await page.getByRole("button", { name: "원본 복원" }).click();
  await expect(page.locator(".plus")).toContainText("14일");
  await expect(page.locator(".caserow").first()).toContainText("승인");
});

test("unparsed text remains in review", async ({ page }) => {
  await page.getByRole("button", { name: "정책 편집" }).click();
  await page
    .getByRole("textbox", { name: "후보 정책 원문" })
    .fill("모든 고객에게 무료 반품을 제공한다.");
  await page.getByRole("button", { name: "변경 분석" }).click();
  await expect(page.locator(".warning")).toContainText("해석할 수 없는 조항");
  await navigate(page, "정책 원문");
  await expect(page.locator("pre").last()).toContainText("무료 반품");
});

test("a non-retroactive policy protects earlier orders", async ({ page }) => {
  await page.getByRole("button", { name: "정책 편집" }).click();
  await page.getByRole("combobox").selectOption("new_orders_only");
  await page.getByRole("button", { name: "변경 분석" }).click();
  await expect(
    page.getByRole("heading", { name: "정책 변경 미리보기", level: 1 }),
  ).toBeVisible();
  await page.getByRole("searchbox").fill("T01");
  await expect(page.locator(".caserow")).toContainText("보호 대상");
  await page.locator(".caserow").click();
  await expect(page.getByRole("dialog")).toContainText("신규 구매만 적용");
});

test("show the approved window comparison and recompute a preview", async ({
  page,
}) => {
  await expect(page.locator(".window-summary")).toContainText("구매 후 8~14일");
  await page.getByRole("button", { name: "정책 편집" }).click();
  const text = page.getByRole("textbox", { name: "후보 정책 원문" });
  await text.fill((await text.inputValue()).replace("14일 이내", "8일 미만"));
  await page.getByRole("button", { name: "변경 분석" }).click();
  await expect(page.locator(".window-summary")).toContainText(
    "허용되는 날짜는 같습니다",
  );
});

test("quick checks open evidence and update with the calendar window", async ({
  page,
}) => {
  await navigate(page, "영향 지도");
  const quick = page.getByRole("region", { name: /빠른 검증 대상/ });
  await expect(quick.getByRole("heading")).toContainText("9 / 12");
  await expect(quick.getByRole("button")).toHaveText([
    "R10",
    "R08",
    "R14",
    "R15",
    "R07",
    "F72",
    "F48",
    "F49",
    "T01",
  ]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await quick.getByRole("button", { name: "R10" }).click();
  await expect(page.getByRole("dialog")).toContainText("직접 영향 · 신청일");
  await expect(page.getByRole("dialog")).toContainText("거절 → 승인");
  await page.getByRole("button", { name: "닫기" }).click();
  await page.getByRole("button", { name: "정책 편집" }).click();
  const area = page.getByRole("textbox", { name: "후보 정책 원문" });
  await area.fill((await area.inputValue()).replace("14일", "9일"));
  await page.getByRole("button", { name: "변경 분석" }).click();
  await expect(page.locator(".plus")).toContainText("9일");
  await navigate(page, "영향 지도");
  await expect(quick.getByRole("heading")).toContainText("7 / 12");
  await expect(quick.getByRole("button")).toHaveText([
    "R08",
    "R10",
    "R07",
    "F72",
    "F48",
    "F49",
    "T01",
  ]);
  await quick.getByRole("button", { name: "R10" }).click();
  await expect(page.getByRole("dialog")).toContainText("인접 경계 · 변경 구간");
  await expect(page.getByRole("dialog")).not.toContainText("거절 → 승인");
});

test("inspect merged evidence, controls and unselected cases", async ({
  page,
}, info) => {
  await navigate(page, "영향 지도");
  await page.getByText("검색 경로별 후보", { exact: false }).click();
  const controls = page.getByRole("group", { name: "검색 경로 필터" });
  const matches = page.getByRole("group", { name: "검색 경로별 사례" });
  await expect(matches.getByRole("button")).toHaveCount(11);
  await controls.getByRole("button", { name: "의미 검색 4" }).click();
  await expect(matches.getByRole("button")).toHaveText([
    "R15",
    "R07",
    "R14",
    "F49",
  ]);
  await controls.getByRole("button", { name: "필수 검증 9" }).click();
  await expect(matches.getByRole("button")).toHaveCount(9);
  await expect(
    controls.getByRole("button", { name: "필수 검증 9", pressed: true }),
  ).toHaveCSS("background-color", "rgb(62, 80, 216)");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/evidence-" + info.project.name + ".png",
      fullPage: true,
    });
  await matches.getByRole("button", { name: "F49" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("키워드 · 의미 검색 · 필수 검증");
  await expect(dialog).toContainText("거절 → 거절");
  await dialog.getByRole("button", { name: "닫기" }).click();
  await controls.getByRole("button", { name: "미선정 1" }).click();
  await expect(matches.getByRole("button")).toHaveText(["S01"]);
});
