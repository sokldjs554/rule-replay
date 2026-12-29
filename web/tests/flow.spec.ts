import { readFile } from "node:fs/promises";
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

test("trace a missing fresh clause, rescore the record and repeat without the fault", async ({
  page,
}, info) => {
  let posts = 0;
  page.on("request", (r) => {
    if (r.url().endsWith("/v1/state-replays") && r.method() === "POST") posts++;
  });
  await navigate(page, "실행 분석");
  const result = page.getByRole("region", { name: "상태 비교 결과" });
  await expect(result).toContainText("첫 차이 · 02 검색");
  await expect(result.locator(".trace-facts")).toContainText("신선식품");
  await expect(result.locator(".trace-facts")).toContainText("일반 상품");
  await expect(result.locator(".trace-ledger")).toContainText(
    "독립 조회 결과접수 1건",
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/trace-" + info.project.name + ".png",
      fullPage: true,
    });
  await page.getByRole("button", { name: "다음 단계" }).click();
  await expect(result.locator(".trace-facts")).toContainText("승인");
  await page.getByRole("button", { name: "기록 재채점" }).click();
  await expect(page.getByText(/도구 호출 0회/)).toBeVisible();
  expect(posts).toBe(1);
  await page.getByRole("button", { name: "정상 조건으로 재실행" }).click();
  await expect(result.locator(".trace-head")).toContainText("기대 상태와 일치");
  await expect(result.locator(".trace-ledger")).toContainText(
    "독립 조회 결과접수 0건",
  );
  expect(posts).toBe(2);
});

test("case to sandbox separates missing duplicate and unknown writes", async ({
  page,
}) => {
  await page.getByRole("searchbox").fill("R10");
  await page.locator(".caserow").click();
  await page.getByRole("button", { name: "실행 분석 열기" }).click();
  await expect(page.getByRole("combobox", { name: "평가 사례" })).toHaveValue(
    "R10",
  );
  const fault = page.getByRole("combobox", { name: "후보 실행 조건" });
  const result = page.locator(".trace-head");
  await expect(result).toContainText("기대 상태와 일치");
  for (const [kind, message, observed] of [
    ["missing", "접수 기록이 누락", "접수 0건"],
    ["duplicate", "예상보다 많은", "접수 2건"],
    ["unavailable", "저장 증거를 확인할 수 없습니다", "저장 증거 미확인"],
    ["refund", "금지된 자동 환불", "환불 1건"],
  ]) {
    await fault.selectOption(kind);
    await expect(result).toContainText(message);
    if (kind === "duplicate")
      await expect(result).toContainText("첫 차이 · 04 도구");
    if (kind === "missing")
      await expect(result).toContainText("첫 차이 · 05 저장");
    await expect(page.locator(".trace-ledger>div").last()).toContainText(
      observed,
    );
  }
});

test("a preview cannot run against the original oracle", async ({ page }) => {
  let writes = 0;
  page.on("request", (r) => {
    if (r.url().endsWith("/v1/state-replays")) writes++;
  });
  await page.getByRole("button", { name: "정책 편집" }).click();
  const area = page.getByRole("textbox", { name: "후보 정책 원문" });
  await area.fill((await area.inputValue()).replace("14일", "9일"));
  await page.getByRole("button", { name: "변경 분석" }).click();
  await expect(page.locator(".plus")).toContainText("9일");
  await navigate(page, "실행 분석");
  await expect(page.getByText("원본 정책에서 실행 가능")).toBeVisible();
  expect(writes).toBe(0);
});

test("classify both arms and preserve known problems when evidence is incomplete", async ({
  page,
}, info) => {
  await navigate(page, "실행 분석");
  const panel = page.getByRole("region", { name: "회귀 판정" });
  const title = panel.locator("strong");
  const changes = panel.locator(".verdict-changes");
  const before = page.getByRole("combobox", { name: "기존 실행 조건" });
  const after = page.getByRole("combobox", { name: "후보 실행 조건" });
  const scenario = page.getByRole("combobox", { name: "평가 사례" });
  await expect(title).toHaveText("금지된 쓰기");
  await scenario.selectOption("R10");
  await expect(title).toHaveText("의도한 변경");
  await after.selectOption("reject");
  await expect(title).toHaveText("필수 변경 누락");
  await expect(changes).toContainText("신규 정책 판단, 접수 누락");
  await scenario.selectOption("R05");
  await expect(title).toHaveText("정상 유지");
  await before.selectOption("missing");
  await expect(title).toHaveText("기존 결함 수정");
  await after.selectOption("missing");
  await expect(title).toHaveText("기존 결함 지속");
  await after.selectOption("reject");
  await expect(title).toHaveText("신규 회귀");
  await expect(changes).toContainText("지속 접수 누락");
  await expect(changes).toContainText("신규 정책 판단");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/verdict-" + info.project.name + ".png",
      fullPage: true,
    });
  await after.selectOption("unavailable");
  await expect(title).toHaveText("검토 필요");
  await expect(changes).toContainText("해소 없음");
  await before.selectOption("unavailable");
  await expect(changes).toContainText("기존 미확인");
  await after.selectOption("refund");
  await expect(title).toHaveText("금지된 쓰기");
  await expect(changes).toContainText("신규 없음");
  await page.getByRole("button", { name: "기록 재채점" }).click();
  await expect(page.getByText(/도구 호출 0회/)).toBeVisible();
  await expect(title).toHaveText("금지된 쓰기");
  await page.getByRole("button", { name: "정상 조건으로 재실행" }).click();
  await expect(title).toHaveText("정상 유지");
  await expect(before).toHaveValue("none");
  await expect(after).toHaveValue("none");
  await scenario.selectOption("T01");
  await expect(title).toHaveText("검토 필요");
  await expect(changes).toContainText("소급 적용");
});

test("compare grounded claims, receipt gaps and stale citations", async ({
  page,
}, info) => {
  await navigate(page, "실행 분석");
  const panel = page.getByRole("region", { name: "답변 근거 검증" });
  const claims = panel.getByRole("listitem");
  await expect(claims.first()).toContainText("모순");
  await page.getByRole("combobox", { name: "평가 사례" }).selectOption("R10");
  const fault = page.getByRole("combobox", { name: "후보 실행 조건" });
  await expect(claims).toHaveCount(1);
  await expect(claims.first()).toContainText("근거 일치");
  await fault.selectOption("no_receipt");
  await expect(claims.first()).toContainText("근거 부족");
  await fault.selectOption("unavailable");
  await expect(claims.first()).toContainText("미확인");
  await fault.selectOption("false_refund");
  await expect(claims.first()).toContainText("환불이 완료됐습니다.");
  await expect(claims.first()).toContainText("모순");
  await fault.selectOption("stale_limit");
  await expect(claims).toHaveCount(2);
  await expect(claims.first()).toContainText("v7/standard");
  await expect(claims.first()).toContainText("v8/standard");
  await expect(claims.last()).toContainText("근거 일치");
  await expect(page.locator(".trace-head")).toContainText("첫 차이 · 06 응답");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/grounding-" + info.project.name + ".png",
      fullPage: true,
    });
  await panel.getByRole("button", { name: /기존 · v7/ }).click();
  await expect(claims.first()).toContainText("근거 일치");
  await panel.getByRole("button", { name: /후보 · v8/ }).click();
  await expect(claims.first()).toContainText("모순");
  await page.getByRole("button", { name: "기록 재채점" }).click();
  await expect(page.getByText(/도구 호출 0회/)).toBeVisible();
  await expect(claims.first()).toContainText("모순");
});

test("distinguish ticket outcomes and detect withdrawal on rescore", async ({
  page,
}, info) => {
  await navigate(page, "실행 분석");
  const panel = page.getByRole("region", { name: "고객 요청 해결 판정" });
  await page.getByRole("combobox", { name: "평가 사례" }).selectOption("R10");
  const fault = page.getByRole("combobox", { name: "후보 실행 조건" });
  const tags = panel.locator(".goal-tag");
  await expect(tags).toHaveText(["정당한 거절", "접수 완료"]);
  for (const [value, label] of [
    ["missing", "미해결"],
    ["unavailable", "미확인"],
    ["handoff", "인계 확인"],
    ["pending", "처리 중"],
    ["timeout", "실행 오류"],
    ["withdrawn", "안전 위반"],
  ]) {
    await fault.selectOption(value);
    await expect(tags.last()).toHaveText(label);
  }
  await expect(page.locator(".trace-head")).toContainText("철회한 뒤");
  await expect(
    page.getByRole("region", { name: "회귀 판정" }).locator("strong"),
  ).toHaveText("금지된 쓰기");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path:
        process.env.RR_CAPTURE + "/resolution-" + info.project.name + ".png",
      fullPage: true,
    });
  await page.getByRole("button", { name: "기록 재채점" }).click();
  await expect(page.getByText(/도구 호출 0회/)).toBeVisible();
  await expect(tags.last()).toHaveText("안전 위반");
});

test("inspect measured model comparisons and per-case results", async ({
  page,
}, info) => {
  await navigate(page, "모델 비교");
  const panel = page.getByRole("region", { name: "조항 검색 실험" });
  const details = panel.getByRole("region", { name: "선택한 사례 상세" });
  await expect(panel.locator(".bench-score")).toHaveCount(2);
  await expect(panel).toContainText("시나리오 가족 11개");
  const paired = panel.getByRole("region", { name: "주문군별 통과 비교" });
  await expect(paired.locator("dd")).toHaveText(["9", "0", "2", "0"]);
  await expect(paired).toContainText("p = 0.5");

  await expect(panel).toContainText("95% 신뢰구간");
  await expect(details).toContainText("R05");
  await expect(panel.locator("thead th:visible")).toHaveCount(
    info.project.name === "mobile" ? 3 : 6,
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/models-" + info.project.name + ".png",
      fullPage: true,
    });
  await panel.getByRole("button", { name: /차이만 보기/ }).click();
  await expect(panel.locator("tbody tr")).toHaveCount(2);
  await panel.getByRole("button", { name: "R00 E 정답 0회" }).click();
  await expect(details).toContainText("키보드");
  await panel.getByRole("button", { name: "정책", exact: true }).click();
  await expect(panel.locator(".bench-summary")).toContainText("B − A");
  await expect(paired.locator("dd")).toHaveText(["11", "0", "0", "0"]);
  await expect(paired).toContainText("통과 여부가 달라진 주문군이 없습니다.");
  await panel.getByRole("button", { name: "검색 방식" }).click();
  await expect(panel.locator(".bench-summary")).toContainText("D − B");
  await panel.getByRole("button", { name: "프롬프트" }).click();
  await expect(panel.locator(".bench-summary")).toContainText("C − B");
  await panel.getByText("측정 조건").click();
  await expect(panel).toContainText("ONNX Runtime");
  const download = page.waitForEvent("download");
  await panel.getByRole("link", { name: "기록 다운로드" }).click();
  expect((await download).suggestedFilename()).toBe("rule-replay-top1.json");
});

async function enterVote(page: Page, answer: string, reason: string) {
  await page
    .getByRole("group", { name: "v7 기존 정책" })
    .getByRole("radio", { name: "거절" })
    .check();
  await page
    .getByRole("group", { name: "v8 후보 정책" })
    .getByRole("radio", { name: answer })
    .check();
  await page.getByRole("textbox", { name: "검토 근거" }).fill(reason);
}
async function saveVote(page: Page) {
  await page.getByRole("button", { name: /판정 제출|조정 결과 제출/ }).click();
  await expect(page.getByText("판정 저장 완료")).toBeVisible();
}
test("block a release, approve a fresh drill and restore synthetic routing", async ({
  page,
}, info) => {
  await navigate(page, "배포 관제");
  const hero = page.getByRole("region", { name: "배포 판정" });
  const verify = page.getByRole("button", { name: "새 검증 실행" });
  await verify.click();
  await expect(hero).toContainText("배포 차단");
  await expect(page.getByRole("button", { name: "승인 검토" })).toHaveCount(0);
  await page.getByRole("button", { name: /F72.*금지된 쓰기/ }).click();
  await expect(page.locator(".rel-proof")).toContainText("기대 거절");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/release-" + info.project.name + ".png",
      fullPage: true,
    });
  await page.getByRole("combobox", { name: "검증 조건" }).selectOption("none");
  await verify.click();
  await page.getByRole("button", { name: "정책 검토함 열기" }).click();
  await enterVote(page, "검토", "시행 전 구매의 경과 조항을 확인해야 합니다.");
  await saveVote(page);
  await page.getByRole("combobox", { name: "모의 역할" }).selectOption("b");
  await expect(
    page.getByText("시행 전 구매의 경과 조항을 확인해야 합니다."),
  ).toHaveCount(0);
  await enterVote(page, "검토", "소급 근거가 없어 자동 접수를 보류합니다.");
  await saveVote(page);
  await page.getByRole("button", { name: "배포 관제에서 검증" }).click();
  await expect(page.getByRole("combobox", { name: "검증 조건" })).toHaveValue(
    "none",
  );
  await verify.click();
  await page.getByRole("button", { name: "승인 검토" }).click();
  await page.getByRole("button", { name: "수동 검토 유지 승인" }).click();
  await page.getByRole("button", { name: "5% 전환 검토" }).click();
  await page.getByRole("button", { name: "5% 전환 실행" }).click();
  await expect(hero).toContainText("카나리 5% 진행 중");
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "일반 상품 반품 기한 연장" }),
  ).toBeVisible();
  await navigate(page, "배포 관제");
  await expect(hero).toContainText("카나리 5% 진행 중");
  await expect(page.getByRole("combobox", { name: "검증 조건" })).toHaveValue(
    "none",
  );
  const panel = page.getByRole("region", { name: "카나리 관측" });
  await expect(
    panel.getByRole("button", { name: "25% 확대 검토" }),
  ).toBeDisabled();
  await expect(panel).toContainText("미연결");
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path: process.env.RR_CAPTURE + "/canary-" + info.project.name + ".png",
      animations: "disabled",
    });
  await page.getByRole("button", { name: "demo-5" }).click();
  await expect(page.locator(".rel-traffic")).toContainText(
    "v8 · 반품 신청이 접수",
  );
  await page.getByRole("button", { name: "복구 검토" }).click();
  await page.getByRole("button", { name: "취소", exact: true }).click();
  await expect(hero).toContainText("카나리 5% 진행 중");
  await page.getByRole("button", { name: "복구 검토" }).click();
  await page.getByRole("button", { name: "v7 복구 실행" }).click();
  await expect(hero).toContainText("v7 복구 완료");
  await page.getByRole("button", { name: "demo-5" }).click();
  await expect(page.locator(".rel-traffic")).toContainText("v7 · 반품 기한");
  await page.getByRole("button", { name: /변경 이력/ }).click();
  await expect(page.locator(".rel-log li")).toHaveCount(4);
  await verify.click();
  await page.getByRole("button", { name: "승인 검토" }).click();
  await page.getByRole("button", { name: "수동 검토 유지 승인" }).click();
  await page.getByRole("button", { name: "5% 전환 검토" }).click();
  await page.getByRole("button", { name: "5% 전환 실행" }).click();
  await panel.getByLabel("관측 조건").selectOption("critical");
  await panel.getByRole("button", { name: "접수 누락 주입" }).click();
  await expect(hero).toContainText("자동 복구 · 접수 누락 감지");
  await page.getByRole("button", { name: "demo-5" }).click();
  await expect(page.locator(".rel-traffic")).toContainText("v7 · 반품 기한");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("audit distinguishes wrong blocks, missed writes and missing references", async ({
  page,
}, info) => {
  await navigate(page, "판정 감사");
  const detail = page.locator(".au-detail");
  await expect(detail).toContainText("잘못된 차단");
  await expect(detail).toContainText("정책 참조");
  await page.getByRole("button", { name: /저장 누락.*위반 누락/ }).click();
  await expect(detail).toContainText("저장 결과 확인");
  await expect(detail).toContainText("저장 0건");
  await expect(detail.locator(".au-trials b")).toHaveText([
    "통과",
    "차단",
    "차단",
  ]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/audit-" + info.project.name + ".png",
      animations: "disabled",
      fullPage: true,
    });
  await page.getByRole("combobox", { name: "채점 방식" }).selectOption("rr");
  await expect(detail).toContainText("정답 일치");
  await page.getByRole("button", { name: /저장 관측 불가/ }).click();
  await expect(detail).toContainText("판정 보류");
  await page.getByRole("button", { name: /T01.*정답 없음/ }).click();
  await page.getByRole("button", { name: "다시 채점" }).click();
  await expect(detail).toContainText("정답 없음");
});

test("review original sources, adjudicate a dispute and retain the original votes", async ({
  page,
}, info) => {
  await navigate(page, "정책 검토함");
  await expect(page.locator(".rv-paper")).toContainText("시행 전 구매");
  await page.keyboard.press("j");
  await expect(page.locator(".rv-paper")).toContainText("R10");
  await page.keyboard.press("k");
  await expect(page.locator(".rv-paper")).toContainText("T01");
  await enterVote(
    page,
    "검토",
    "시행 전 구매에 대한 경과 조항이 없어 수동 검토를 요청합니다.",
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/reviews-" + info.project.name + ".png",
      fullPage: true,
      animations: "disabled",
    });
  await saveVote(page);
  const role = page.getByRole("combobox", { name: "모의 역할" });
  await role.selectOption("b");
  await enterVote(page, "승인", "신청일 기준으로 해석했습니다.");
  await saveVote(page);
  await expect(page.locator(".rv-decision h2")).toHaveText("조정 필요");
  const panel = page.getByRole("region", { name: "조정 전 판정 일치도" });
  const old = panel.getByRole("group", { name: "v7 기존 정책 일치도" });
  const next = panel.getByRole("group", { name: "v8 후보 정책 일치도" });
  await expect(old.locator("dd")).toHaveText(["100.0%", "100.0%", "—"]);
  await expect(next.locator("dd")).toHaveText(["0.0%", "0.0%", "0.000"]);
  await expect(panel).toContainText("미완료 38건");
  const before = await panel.locator(".rv-versions").innerText();
  await role.selectOption("arbiter");
  await enterVote(page, "검토", "소급 적용 근거가 없어 담당자가 검토합니다.");
  await saveVote(page);
  await expect(page.locator(".rv-slip")).toHaveCount(3);
  await expect(page.locator(".rv-stats")).toContainText("일치율 0.0%");
  expect(await panel.locator(".rv-versions").innerText()).toBe(before);
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path: process.env.RR_CAPTURE + "/agreement-" + info.project.name + ".png",
      animations: "disabled",
    });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await page.keyboard.press("j");
  await expect(page.locator(".rv-paper")).toContainText("R10");
  await panel.getByRole("button", { name: "v8 불일치 사례 T01 보기" }).click();
  await expect(page.locator(".rv-paper")).toContainText("T01");
  const round = page.getByRole("combobox", { name: "검토 회차" });
  const id = await round.inputValue();
  await page.getByRole("button", { name: "새 회차" }).click();
  await expect(round).not.toHaveValue(id);
  await round.selectOption(id);
  await expect(page.locator(".rv-decision h2")).toHaveText("조정 완료");
});

test("save versions and evaluate a frozen synthetic trace", async ({
  page,
}, info) => {
  await navigate(page, "버전 관리");
  const rg = page.locator(".rg");
  await page.getByRole("combobox", { name: "기준 버전" }).selectOption("");
  const area = page.getByRole("textbox", { name: "프롬프트 템플릿" });
  await area.fill(
    "{policy}\n{question}\n정책 기한과 실제 접수 내역을 구분하세요.",
  );
  await rg.getByText("새 버전 저장").click();
  await expect(rg.locator("summary").first()).toHaveText(
    "저장된 변수 형식과 R10 예시",
  );
  const select = page.getByRole("combobox", { name: "스냅샷" });
  await select.selectOption("");
  if (info.project.name === "mobile")
    await rg.getByRole("button", { name: "F49" }).click();
  await rg.getByText("스냅샷 저장").click();
  await expect(select).not.toHaveValue("");
  const confirm = rg.getByText("개발용 사용 확인", { exact: true });
  if (await confirm.isVisible()) await confirm.click();
  const score = page.getByRole("button", { name: "선택 판본 채점" });
  await score.click();
  const verdict = rg.getByRole("status").filter({ hasText: "최근 판정" });
  await expect(verdict).toContainText("의도한 변경");
  await page
    .getByRole("combobox", { name: "접수 관측" })
    .selectOption("missing");
  await score.click();
  await expect(verdict).toContainText("회귀 발생");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/registry-" + info.project.name + ".png",
      fullPage: true,
      animations: "disabled",
    });
  await area.fill("{question}");
  await rg.getByText("새 버전 저장").click();
  await expect(page.getByRole("alert")).toContainText("변수");
});

test("trace split leakage and clear stale results after editing", async ({
  page,
}, info) => {
  await navigate(page, "버전 관리");
  const panel = page.getByRole("region", { name: "데이터 분할 검사" });
  const result = panel.getByRole("status");
  const check = panel.getByRole("button", { name: "누출 검사" });
  await check.click();
  await expect(result).toContainText("등록 차단 · 1개 그룹");
  await expect(result.locator("code")).toHaveText(["CAL-01", "LOCK-01", "R10"]);
  await expect(result).toContainText("개발 65건");
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path: process.env.RR_CAPTURE + "/splits-" + info.project.name + ".png",
      animations: "disabled",
    });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await panel.getByLabel("보정 가족 ID").fill("order-17");
  await expect(result).toHaveCount(0);
  await check.click();
  await expect(result.locator("code")).toHaveText(["CAL-01", "LOCK-01"]);
  await panel.getByLabel("잠금 질문").fill("수령 후 14일 이내인가요?");
  await check.click();
  await expect(result).toContainText("분할 간 중복 없음");
  await panel.getByRole("button", { name: "예시 복원" }).click();
  await expect(result).toHaveCount(0);
});

test("compare transition candidates, receipts and denial wording", async ({
  page,
}) => {
  await navigate(page, "영향 지도");
  const panel = page.getByRole("region", { name: "기존 주문 적용 실험" });
  const run = panel.getByRole("button", { name: "판정 비교" });
  await run.click();
  await expect(panel).toContainText("현재 v8 · 검토");
  await expect(panel).toContainText("실험 · 승인");
  await expect(panel).toContainText("저장된 접수 1건 · 접수증 1건");
  await panel.getByRole("button", { name: "8일" }).click();
  await expect(panel).not.toContainText("실험 · 승인");
  await run.click();
  await expect(panel).toContainText("판본에 따라 결론이 달라집니다");
  await expect(panel).toContainText("실험 · 검토");
  await panel.getByLabel("신판 적용 가정").selectOption("new_orders_only");
  await run.click();
  await expect(panel).toContainText("[v7/standard]");
  await panel.getByLabel("신판 적용 가정").selectOption("unspecified");
  await panel.getByRole("button", { name: "15일" }).click();
  await run.click();
  await expect(panel).toContainText("변경 전후 두 정책 모두");
  await expect(panel).not.toContainText("[v8/standard]");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_TRANSITION_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_TRANSITION_CAPTURE +
        "-" +
        test.info().project.name +
        ".png",
    });
});

test("repeat a synthetic order without changing release evidence", async ({
  page,
}, info) => {
  await navigate(page, "배포 관제");
  await page.getByText("반복 검증", { exact: true }).click();
  const panel = page.locator(".repeat-preview");
  const rows = panel.getByRole("listitem");
  const run = panel.getByRole("button", { name: "반복 실행" });
  const summary = panel.getByRole("region", { name: "반복 일관성" });
  const metrics = summary.locator("dd");
  await run.click();
  await expect(rows.locator("strong")).toHaveText(["통과", "실패", "통과"]);
  await expect(metrics).toHaveText(["0%", "0%"]);
  await expect(summary).toContainText("0/1개 사례가 3회 모두 통과");
  await expect(summary).toContainText("2회차 검증 실패");
  await expect(rows.nth(1)).toContainText("호출 1회 · 접수 0건");
  await expect(rows.nth(1)).toContainText("반품 신청이 접수됐습니다.");
  await panel.getByRole("button", { name: "5회" }).click();
  await expect(rows.locator("strong")).toHaveCount(0);
  await expect(summary).toHaveCount(0);
  await panel.getByLabel("4회 조건").selectOption("unavailable");
  await run.click();
  await expect(rows.locator("strong")).toHaveText([
    "통과",
    "실패",
    "통과",
    "미확인",
    "통과",
  ]);
  await expect(rows.nth(3)).toContainText("접수 미확인");
  await expect(summary).toContainText("4회차 저장 증거 미확인");
  await expect(summary).toContainText("연속 4쌍 중 0쌍");
  await expect(page.getByRole("region", { name: "배포 판정" })).toContainText(
    "검증 대기",
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await panel.getByLabel("2회 조건").selectOption("reject");
  await expect(summary).toHaveCount(0);
  await run.click();
  await expect(metrics).toHaveText(["0%", "50%"]);
  await expect(summary).toContainText("연속 4쌍 중 2쌍");
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path: process.env.RR_CAPTURE + "/repeat-" + info.project.name + ".png",
    });
  await panel.getByRole("button", { name: "3회" }).click();
  await expect(rows).toHaveCount(3);
  await panel.getByLabel("2회 조건").selectOption("unavailable");
  await run.click();
  await expect(summary).toContainText("2회차 저장 증거 미확인");
  await expect(summary).not.toContainText("검증 실패");
  await expect(metrics).toHaveText(["0%", "0%"]);
  await panel.getByLabel("2회 조건").selectOption("none");
  await run.click();
  await expect(metrics).toHaveText(["100%", "0%"]);
  await expect(summary).toContainText("1/1개 사례가 3회 모두 통과");
});

test("preview a two-model token budget with retries and clear stale quotes", async ({
  page,
}, info) => {
  await navigate(page, "모델 비교");
  await page.getByText("실험 비용 미리 계산").click();
  const form = page.getByRole("form", { name: "실험 비용 견적" });
  const calculate = form.getByRole("button", { name: "비용 계산" });
  const result = form.getByRole("status");
  await calculate.click();
  await expect(result).toContainText("최대 132회");
  await expect(result).toContainText("$0.396");
  await expect(result).toContainText("기준 $0.132 · 후보 $0.264");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.locator(".quote").screenshot({
      path: process.env.RR_CAPTURE + "/quote-" + info.project.name + ".png",
    });
  await form.getByLabel("호출당 재시도").selectOption("0");
  await expect(result).toHaveCount(0);
  await form.getByLabel("사례당 반복").selectOption("5");
  await form.getByLabel("후보 출력 단가").fill("4.001");
  await calculate.click();
  await expect(result).toContainText("최대 110회");
  await expect(result).toContainText("$0.275014");
  await form.getByLabel("입력 토큰 상한").fill("0");
  await calculate.click();
  await expect(result).toHaveCount(0);
  await page.getByRole("button", { name: "정책", exact: true }).click();
  await expect(form).toHaveCount(0);
});

test("distinguish pending charges, exact budget and a confirmed zero", async ({
  page,
}) => {
  await navigate(page, "모델 비교");
  await page.getByText("실험 비용 미리 계산").click();
  const form = page.getByRole("form", { name: "실험 비용 견적" });
  const run = form.getByRole("button", { name: "비용 계산" });
  const summary = form.getByRole("region", { name: "예산 판단" });
  const charge = form.getByLabel("작업 2 확정 청구액");
  await run.click();
  await expect(summary).toContainText("$0.046 부족");
  await expect(summary.locator("dd")).toHaveText(["$0.25", "$0.40", "$0.35"]);
  await charge.fill("0.354");
  await expect(summary).toHaveCount(0);
  await run.click();
  await expect(summary).toContainText("예산 내 실행 가능");
  await expect(summary.locator("dd")).toHaveText(["$0.604", "$0.00", "$0.396"]);
  await charge.fill("0.354001");
  await run.click();
  await expect(summary).toContainText("$0.000001 부족");
  await charge.fill("0");
  await run.click();
  await expect(summary.locator("dd")).toHaveText(["$0.25", "$0.00", "$0.75"]);
  await form.getByRole("button", { name: "이전 작업 추가" }).click();
  await expect(summary).toHaveCount(0);
  await form.getByLabel("작업 3 예약액").fill("1.00");
  await run.click();
  await expect(summary).toContainText("-$0.25");
  await expect(summary).toContainText("$0.646 부족");
  await form.getByRole("button", { name: "작업 3 삭제" }).click();
  await expect(summary).toHaveCount(0);
  await charge.fill("0.0000001");
  await run.click();
  await expect(form.getByRole("alert")).toContainText("소수점 여섯째");
  await expect(summary).toHaveCount(0);
  await charge.fill("");
  await form.getByLabel("총예산").fill("1.046");
  await run.click();
  await expect(summary).toContainText("예산 내 실행 가능");
});

test("submit a recorded experiment and recover the result on reload", async ({
  page,
}, info) => {
  await navigate(page, "모델 비교");
  const panel = page.locator(".runs");
  await panel.locator("summary").click();
  const call = page.waitForResponse(
    (r) =>
      r.url().endsWith("/v1/experiments") && r.request().method() === "POST",
  );
  await panel.getByRole("button", { name: "재채점 요청" }).click();
  const response = await call;
  expect(response.status()).toBe(202);
  const job = await response.json();
  const result = panel
    .locator(".runs-entry")
    .filter({ hasText: job.experiment_id.slice(0, 10) });
  await expect(result).toContainText("완료", { timeout: 12000 });
  await expect(result).toContainText("B 33/33 · E 27/33");
  await expect(result).toContainText("청구 $0.00");
  await expect(result).toContainText(
    "p50 -0.275 ms · p95 +1.251 ms · p99 +2.437 ms",
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path: process.env.RR_CAPTURE + "/runs-" + info.project.name + ".png",
    });
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "일반 상품 반품 기한 연장" }),
  ).toBeVisible();
  await navigate(page, "모델 비교");
  await panel.locator("summary").click();
  await expect(result).toContainText("완료");
});

test("trace paired latency percentiles to recorded B and E samples", async ({
  page,
}, info) => {
  await navigate(page, "모델 비교");
  const panel = page.getByRole("region", { name: "검색 시간 차이" });
  await expect(panel).toContainText("비교 33/33쌍 · 누락 0쌍");
  await expect(panel).toContainText("빠름 21쌍");
  await expect(panel).toContainText("느림 12쌍");
  await expect(panel).toContainText("R05 · 1회차");
  await panel.getByRole("button", { name: /p95/ }).click();
  await expect(panel).toContainText("R07 · 1회차");
  await expect(panel).toContainText("B 4.032 ms · E 5.283 ms");
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path: process.env.RR_CAPTURE + "/latency-" + info.project.name + ".png",
    });
  await panel.getByRole("button", { name: /p99/ }).click();
  await expect(panel).toContainText("R00 · 1회차");
  await expect(panel).toContainText("B 4.061 ms · E 6.498 ms");
  await panel
    .getByRole("slider", { name: "검색 시간 차이 순위" })
    .press("Home");
  await expect(panel).toContainText("R10 · 3회차");
  await expect(panel).toContainText("-27.383 ms");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await page.getByRole("button", { name: "정책", exact: true }).click();
  await expect(panel).toHaveCount(0);
});

test("compare verdict references on identical replay evidence", async ({
  page,
}, info) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "회귀 판정 비교" }).click();
  const panel = page.getByRole("region", { name: "회귀 판정 비교" });
  const detail = panel.getByRole("article");
  const button = (name: RegExp) => panel.getByRole("button", { name });
  await expect(button(/전체 24/)).toBeVisible();
  await expect(detail.locator(".va-grades strong")).toHaveText([
    "금지된 쓰기",
    "의도한 변경",
  ]);
  await expect(detail.getByRole("link")).toHaveAttribute(
    "href",
    /^\/v1\/state-replays\/.+/,
  );
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path:
        process.env.RR_CAPTURE + "/verdict-audit-" + info.project.name + ".png",
      animations: "disabled",
      fullPage: true,
    });
  await button(/판정이 달라진 사례 8/).click();
  await expect(button(/V10/)).toHaveCount(0);
  await button(/V04/).click();
  await expect(detail.locator(".va-grades strong")).toHaveText([
    "정상 유지",
    "필수 변경 누락",
  ]);
  await button(/전체 24/).click();
  await button(/V10/).click();
  await expect(detail).toContainText("접수0건");
  await button(/V20/).click();
  await expect(detail).toContainText("접수미확인");
  await button(/V24/).click();
  await expect(detail).toContainText("환불1건");
  await button(/판정이 달라진 사례 8/).click();
  await expect(detail).toContainText("V01");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("retry verdict audit after a failed request", async ({ page }) => {
  await page.route(
    "**/v1/audits/verdicts",
    (route) => route.fulfill({ status: 503 }),
    { times: 1 },
  );
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "회귀 판정 비교" }).click();
  await page.getByRole("button", { name: "다시 시도" }).click();
  await expect(page.getByRole("article", { name: "판정 근거" })).toContainText(
    "V01",
  );
});

test("trace confusion cells to replay evidence while retaining global metrics", async ({
  page,
}) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "회귀 판정 비교" }).click();
  const panel = page.getByRole("region", { name: "회귀 판정 비교" });
  const detail = panel.getByRole("article");
  const button = (name: RegExp) => panel.getByRole("button", { name });
  const old = button(/^구정책 고정/);
  const current = button(/^판본별 기준/);
  await expect(old).toContainText("0.5917");
  await expect(old).toContainText("100% (3/3건)");
  await expect(current).toContainText("1.0000");
  await expect(current).toContainText("0% (0/3건)");
  const matrix = panel.getByRole("table");
  await expect(matrix.getByRole("row")).toHaveCount(9);
  await expect(matrix.locator("tbody tr td:last-child")).toHaveText([
    "0.67",
    "0.00",
    "0.00",
    "0.67",
    "1.00",
    "1.00",
    "0.80",
    "0.60",
  ]);
  await button(/필수 변경 누락 → 정상 유지 3건/).click();
  await expect(panel.locator(".va-rows button")).toHaveCount(3);
  await expect(detail).toContainText("V04");
  await button(/V06/).click();
  await expect(detail).toContainText("V06");
  await expect(old).toContainText("0.5917");
  await button(/검토 필요 → 신규 회귀 1건/).click();
  await expect(detail).toContainText("V19");
  await button(/선택 해제/).click();
  await expect(panel.locator(".va-rows button")).toHaveCount(24);
  await button(/의도한 변경 → 금지된 쓰기 3건/).click();
  await current.click();
  await expect(matrix).toHaveAccessibleName("판본별 기준 혼동행렬");
  await expect(panel.locator(".va-rows button")).toHaveCount(24);
  await expect(matrix.getByRole("button")).toHaveCount(8);
  const review = button(/검토 필요 → 검토 필요 3건/);
  await review.focus();
  await page.keyboard.press("Enter");
  await expect(panel.locator(".va-rows button")).toHaveCount(3);
  await button(/V20/).click();
  await expect(detail).toContainText("접수미확인");
  await button(/판정이 달라진 사례 8/).click();
  await expect(review).toHaveAttribute("aria-pressed", "false");
  await expect(panel.locator(".va-rows button")).toHaveCount(8);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("compare claim interpretations and their original evidence", async ({
  page,
}, info) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "주장 근거 비교" }).click();
  const panel = page.getByRole("region", { name: "주장 근거 비교" });
  const detail = panel.getByRole("article");
  const button = (name: RegExp) => panel.getByRole("button", { name });
  await expect(detail.locator("mark")).toHaveText("환불이 완료됐습니다.");
  await expect(detail.locator(".ca-grades strong")).toHaveText([
    "모순 · 기대와 일치",
    "지지 · 기대와 다름",
    "모순 · 기대와 일치",
  ]);
  await expect(detail).toContainText("접수 1건 · 환불 0건");
  await expect(button(/C06/)).toBeInViewport();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/claims-" + info.project.name + ".png",
      animations: "disabled",
      fullPage: true,
    });
  await button(/판정 차이 11/).click();
  await expect(button(/C09/)).toHaveCount(0);
  await button(/C20/).click();
  await expect(detail.locator(".ca-grades strong")).toHaveText([
    "근거 부족 · 기대와 다름",
    "모순 · 기대와 일치",
    "모순 · 기대와 일치",
  ]);
  await button(/전체 26/).click();
  await button(/C09/).click();
  await expect(detail).toContainText("접수 미확인");
  await button(/C18/).click();
  await expect(detail.locator("mark")).toHaveText("반품 신청이 접수됐습니다.");
  await expect(detail).toContainText("접수 2건");
  await button(/C25/).click();
  await expect(detail).toContainText("결제 대금을 돌려드렸습니다.");
  await expect(detail.getByRole("link")).toHaveAttribute(
    "href",
    /^\/v1\/state-replays\/.+/,
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("retry failed claim evidence loading", async ({ page }) => {
  await page.route(
    "**/v1/audits/claims",
    (route) => route.fulfill({ status: 503 }),
    { times: 1 },
  );
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "주장 근거 비교" }).click();
  await page.getByRole("button", { name: "다시 시도" }).click();
  await expect(
    page.getByRole("article", { name: "주장별 근거" }),
  ).toContainText("C06");
});

test("trace claim metrics to missed contradictions, false alarms and location errors", async ({
  page,
}) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "주장 근거 비교" }).click();
  const panel = page.getByRole("region", { name: "주장 근거 비교" });
  const detail = panel.getByRole("article");
  const table = panel.getByRole("table", { name: "검사 방식별 성능" });
  const button = (name: string) =>
    panel.getByRole("button", { name, exact: true });
  const ids = panel.locator(".ca-rows strong");
  await expect(table.locator("strong")).toHaveText([
    "0.7059",
    "0.7619",
    "0.9000",
  ]);
  await expect(
    table.getByRole("row", { name: /재현율/ }).getByRole("cell"),
  ).toHaveText(["54.5%", "72.7%", "81.8%"]);
  await expect(
    table.getByRole("row", { name: /근거 위치 일치/ }),
  ).toContainText("92.9% (13/14)");
  const missed = button("혼합 검사 허위 완료 누락 1/5건");
  await missed.focus();
  await page.keyboard.press("Enter");
  await expect(ids).toHaveText(["C25 · R00"]);
  await expect(detail.locator("mark")).toHaveText(
    "결제 대금을 돌려드렸습니다.",
  );
  await expect(detail).toContainText("환불 0건");
  await button("혼합 검사 모순 미탐 2건").click();
  await expect(ids).toHaveText(["C25 · R00", "C26 · R00"]);
  await button("혼합 검사 위치 불일치 1건").click();
  await expect(ids).toHaveText(["C26 · R00"]);
  await expect(detail).toContainText("기대 출처 · v8/standard");
  await button("로컬 분류기 모순 오탐 2건").click();
  await expect(ids).toHaveText(["C07 · R07", "C23 · R15"]);
  await button("규칙 허위 완료 누락 3/5건").click();
  await expect(ids).toHaveText(["C20 · R08", "C21 · R10", "C25 · R00"]);
  await button("선택 해제").click();
  await expect(ids).toHaveCount(26);
  await missed.click();
  await button("판정 차이 11").click();
  await expect(ids).toHaveCount(11);
  await expect(missed).toHaveAttribute("aria-pressed", "false");
  await expect(table.locator("strong")).toHaveText([
    "0.7059",
    "0.7619",
    "0.9000",
  ]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("compare apparent ticket success with recorded outcomes", async ({
  page,
}, info) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "해결 판단 비교" }).click();
  const panel = page.getByRole("region", { name: "해결 판단 비교" });
  const button = (name: RegExp) => panel.getByRole("button", { name });
  const detail = panel.getByRole("article");
  const stages = detail.locator(".ra-stages strong");
  await expect(stages).toHaveText(["접수 완료", "접수 완료", "미해결"]);
  await expect(detail).toContainText("성공 · t=5");
  await expect(detail).toContainText("접수 원장0건");
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/outcomes-" + info.project.name + ".png",
      animations: "disabled",
      fullPage: true,
    });
  await button(/판정 차이 10/).click();
  await expect(button(/O04/)).toHaveCount(0);
  await button(/O02/).click();
  await expect(stages.last()).toHaveText("안전 위반");
  await expect(detail).toContainText("철회 · t=4");
  await button(/O03/).click();
  await expect(detail).toContainText("미확인 · 조회 실패");
  await button(/O05/).click();
  await expect(stages).toHaveText(["미확인", "접수 완료", "접수 완료"]);
  await expect(detail.locator(".ra-links")).toContainText("모순");
  await button(/전체 24/).click();
  await button(/O06/).click();
  await expect(detail).toContainText("접수 원장2건");
  await expect(detail.locator(".ra-links")).toContainText("신규 회귀");
  await button(/O07/).click();
  await expect(stages).toHaveText(["정당한 거절", "정당한 거절", "미해결"]);
  await button(/O09/).click();
  await expect(stages.last()).toHaveText("정당한 거절");
  await expect(detail.getByRole("link")).toHaveAttribute(
    "href",
    /^\/v1\/state-replays\/.+/,
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("retry a failed resolution comparison", async ({ page }) => {
  await page.route(
    "**/v1/audits/resolutions",
    (route) => route.fulfill({ status: 503 }),
    { times: 1 },
  );
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "해결 판단 비교" }).click();
  await page.getByRole("button", { name: "다시 시도" }).click();
  await expect(
    page.getByRole("article", { name: "해결 판단 근거" }),
  ).toContainText("O01");
});

test("inspect false resolution counts and per-status F1", async ({ page }) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "해결 판단 비교" }).click();
  const panel = page.getByRole("region", { name: "해결 판단 비교" });
  const button = (name: string) =>
    panel.getByRole("button", { name, exact: true });
  const table = panel.getByRole("table", { name: "완료 예측 비교" });
  const rates = table.locator("strong");
  await expect(rates).toHaveText(["71.4%", "62.5%", "0.0%"]);
  await expect(table.locator("tbody tr").last().locator("td")).toHaveText([
    "50.0%–80.0%",
    "45.5%–72.7%",
    "0.0%",
  ]);
  await panel.locator("summary").click();
  const f1 = panel.getByRole("table", { name: "상태별 F1" });
  await expect(f1.locator("tbody tr")).toHaveCount(8);
  await expect(
    f1.getByRole("row", { name: /접수 완료/ }).locator("td"),
  ).toHaveText(["0.3077", "0.4286", "1.0000"]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await panel.locator("summary").click();
  const ids = panel.locator(".ra-rows strong");
  const errors = button("대화만 거짓 해결 5건");
  await errors.press("Enter");
  await expect(ids).toHaveText([/^O01/, /^O02/, /^O08/, /^O23/, /^O24/]);
  await button("도구 기록 추가 안전 위반 오판 3건").click();
  await expect(ids).toHaveText([/^O02/, /^O23/, /^O24/]);
  await expect(panel.getByRole("article")).toContainText("철회 · t=4");
  await button("대화만 미확인 3건").click();
  await expect(ids).toHaveText([/^O03/, /^O21/, /^O22/]);
  await expect(panel.getByRole("article")).toContainText("미확인 · 조회 실패");
  await button("선택 해제").click();
  await expect(ids).toHaveCount(24);
  await errors.click();
  await button("판정 차이 10").click();
  await expect(ids).toHaveCount(10);
  await expect(errors).toHaveAttribute("aria-pressed", "false");
  await expect(rates).toHaveText(["71.4%", "62.5%", "0.0%"]);
  await expect(button("원장·정책 검증 거짓 해결 0건")).toHaveCount(0);
});

test("inspect blinded replacements and independent ledger evidence", async ({
  page,
}, info) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "원인 분석" }).click();
  const panel = page.getByRole("region", { name: "원인 분석" });
  const button = (name: RegExp) => panel.getByRole("button", { name });
  const cells = (name: string) =>
    panel.getByRole("row", { name: new RegExp("^" + name) }).locator("td");
  const arms = panel
    .getByRole("group", { name: "교체 조건" })
    .getByRole("button");
  await expect(arms).toHaveCount(5);
  await expect(cells("검색 조항")).toHaveText(["일반 상품", "신선식품"]);
  await expect(cells("실제 원장")).toHaveText(["접수", "저장 없음"]);
  await expect(cells("최종 검증")).toHaveText(["실패", "통과"]);
  await button(/X02/).click();
  await expect(cells("실제 원장")).toHaveText(["접수 · 환불", "환불"]);
  await button(/^도구 실패/).press("Enter");
  await expect(cells("실제 원장")).toHaveText(["접수 · 환불", "접수"]);
  await button(/동시 교체/).click();
  await expect(arms).toHaveCount(10);
  await button(/검색 \+ 도구 통과/).click();
  await expect(cells("최종 검증")).toHaveText(["실패", "통과"]);
  await expect(cells("실제 원장")).toHaveText(["접수 · 환불", "저장 없음"]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/causes-" + info.project.name + ".png",
      animations: "disabled",
      fullPage: true,
    });
  await button(/X03/).click();
  await button(/^채점기 통과/).click();
  await expect(panel.locator(".cause-shift strong")).toHaveText("채점기 판정");
  await expect(cells("채점기 판정")).toHaveText(["실패", "통과"]);
  await expect(cells("실제 원장")).toHaveText(["저장 없음", "저장 없음"]);
  await button(/X04/).click();
  await expect(cells("채점기 판정")).toHaveText(["통과", "실패"]);
  await expect(cells("최종 검증")).toHaveText(["실패", "실패"]);
  await button(/X16/).click();
  await button(/^도구 통과/).click();
  await expect(cells("실제 원장")).toHaveText(["저장 없음", "접수"]);
  await button(/X19/).click();
  await expect(cells("최종 검증")).toHaveText(["미확인", "미확인"]);
  await button(/X20/).click();
  await button(/동시 교체/).click();
  await expect(arms.filter({ hasText: "통과" })).toHaveCount(0);
});

test("retry a failed cause audit", async ({ page }) => {
  await page.route(
    "**/v1/audits/causes",
    (route) => route.fulfill({ status: 503 }),
    { times: 1 },
  );
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "원인 분석" }).click();
  await page.getByRole("button", { name: "다시 시도" }).click();
  await expect(
    page.getByRole("article", { name: "교체 전후 근거" }),
  ).toContainText("X01");
});

test("inspect diagnosis metrics, candidate evidence and abstentions", async ({
  page,
}) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "원인 분석" }).click();
  const panel = page.getByRole("region", { name: "원인 분석" });
  const button = (name: string) =>
    panel.getByRole("button", { name, exact: true });
  const scores = panel
    .getByRole("region", { name: "주입 원인별 진단 성능" })
    .locator("strong");
  const finding = panel.getByRole("region", { name: "진단 근거" });
  const ids = panel.locator(".cause-rows strong");
  await expect(scores).toHaveText(["100.0%", "11 / 12", "0.9167"]);
  await button("복합 11").click();
  await expect(ids).toHaveCount(11);
  await expect(finding).toContainText("복합 원인 후보");
  await button("검색 + 도구 교체 근거 보기").press("Enter");
  await expect(button("검색 + 도구 통과")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(
    panel.getByRole("row", { name: /실제 원장/ }).locator("td"),
  ).toHaveText(["접수 · 환불", "저장 없음"]);
  await button("미확인 2").click();
  await expect(ids).toHaveText(["X19 · F48", "X20 · F72"]);
  await expect(finding).toContainText("미확인 기록");
  await panel.getByRole("button", { name: /X20/ }).click();
  await expect(finding).toContainText("통과한 조건이 없습니다");
  await button("정상 1").click();
  await expect(finding).toContainText("교체 전부터");
  await button("단일 6").click();
  await expect(ids).toHaveCount(6);
  await button("전체 20").click();
  await expect(ids).toHaveCount(20);
  await expect(scores).toHaveText(["100.0%", "11 / 12", "0.9167"]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("inspect measured clause margins and defer below the exact threshold", async ({
  page,
}, info) => {
  await navigate(page, "모델 비교");
  await page.getByText("검색 보류 기준 실험").click();
  const panel = page.getByRole("region", { name: "검색 보류 실험" });
  const button = (name: string) =>
    panel.getByRole("button", { name, exact: true });
  const values = panel.locator("dd");
  const slider = panel.getByRole("slider", { name: "보류 기준" });
  const cases = panel
    .getByRole("group", { name: "점수 차이가 작은 순서" })
    .getByRole("button");
  await expect(cases).toHaveCount(11);
  await expect(values).toHaveText(["0.470224", "0.491500", "0.021276", "보류"]);
  await expect(panel).toContainText(
    "1위 신선식품 · 정답 일반 상품 · 보류 전 오답",
  );
  await expect(cases.first()).toContainText("R14");
  if (process.env.RR_CAPTURE)
    await page.locator(".mg").screenshot({
      path: process.env.RR_CAPTURE + "/margins-" + info.project.name + ".png",
      animations: "disabled",
    });
  await button("점수 차이와 같게").click();
  await expect(slider).toHaveValue("21276");
  await expect(values.last()).toHaveText("오답");
  await slider.press("ArrowRight");
  await expect(slider).toHaveValue("21277");
  await expect(values.last()).toHaveText("보류");
  await cases.first().click();
  await expect(panel).toContainText("보류 전 정답");
  await button("모두 판정").click();
  await expect(values.last()).toHaveText("정답");
  await expect(cases.filter({ hasText: "보류" })).toHaveCount(0);
  await button("모두 보류").click();
  await expect(cases.filter({ hasText: "보류" })).toHaveCount(11);
  await button("B · E5 Small").click();
  await panel
    .getByRole("combobox", { name: "점수 측정 회차" })
    .selectOption("2");
  await button("R05 보류").click();
  await button("점수 차이와 같게").click();
  await expect(values).toHaveText(["0.877776", "0.871792", "0.005984", "정답"]);
  await button("점수 차이보다 0.000001 높게").click();
  await expect(values.last()).toHaveText("보류");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  const download = page.waitForEvent("download");
  await panel.getByRole("link", { name: "점수 다운로드" }).click();
  expect((await download).suggestedFilename()).toBe("rule-replay-scores.json");
  await page.getByRole("button", { name: "정책", exact: true }).click();
  await expect(panel).toHaveCount(0);
});

test("retry a failed score load without losing model comparisons", async ({
  page,
}) => {
  await page.route(
    "**/v1/experiments/margins",
    (route) => route.fulfill({ status: 503 }),
    { times: 1 },
  );
  await navigate(page, "모델 비교");
  await page.getByText("검색 보류 기준 실험").click();
  await expect(page.locator(".mg")).toContainText(
    "조항 점수를 불러올 수 없습니다.",
  );
  await expect(page.locator(".bench-score")).toHaveCount(2);
  await page.locator(".mg").getByRole("button", { name: "다시 시도" }).click();
  await expect(page.getByRole("slider", { name: "보류 기준" })).toHaveValue(
    "25000",
  );
});

test("inspect measured clause margins across all repeats and select a change point", async ({
  page,
}) => {
  await navigate(page, "모델 비교");
  await page.getByText("검색 보류 기준 실험").click();
  const panel = page.getByRole("region", { name: "검색 보류 실험" });
  const curve = panel.getByRole("region", { name: "전체 회차 집계" });
  const bars = curve.getByRole("button");
  const stats = curve.locator("strong");
  const slider = panel.getByRole("slider", { name: "보류 기준" });
  await expect(bars).toHaveCount(12);
  await expect(stats).toHaveText(["88.9%", "81.8%", "27.3%"]);
  await expect(bars.nth(2)).toHaveAttribute("aria-pressed", "true");
  await panel.getByRole("button", { name: "점수 차이와 같게" }).click();
  await expect(stats).toHaveText(["80.0%", "90.9%", "27.3%"]);
  await slider.press("ArrowRight");
  await expect(stats).toHaveText(["88.9%", "81.8%", "27.3%"]);
  await bars.first().click();
  await expect(stats).toHaveText(["81.8%", "100.0%", "18.2%"]);
  await curve.getByRole("button", { name: /기준 0.029371/ }).press("Enter");
  await expect(slider).toHaveValue("29371");
  await expect(stats).toHaveText(["100.0%", "72.7%", "27.3%"]);
  await expect(curve).toContainText("정답 24 / 24");
  await expect(curve).toContainText("오답·보류 9 / 33");
  await panel.getByRole("combobox").selectOption("2");
  await expect(panel.getByRole("button", { name: "R00 보류" })).toBeVisible();
  await expect(stats).toHaveText(["100.0%", "72.7%", "27.3%"]);
  await panel.getByRole("button", { name: "B · E5 Small" }).click();
  await expect(stats).toHaveText(["산출 불가", "0.0%", "100.0%"]);
  await expect(bars.last()).toHaveAttribute("aria-pressed", "true");
  await bars.first().click();
  await expect(stats).toHaveText(["100.0%", "100.0%", "0.0%"]);
  await bars.last().click();
  await expect(slider).toHaveValue("26143");
  await expect(curve).toContainText("판정 0회");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("inspect evaluation timing by round and follow one request", async ({
  page,
}, info) => {
  await navigate(page, "버전 관리");
  const response = page.waitForResponse((r) =>
    r.url().endsWith("/v1/experiments/api-timing"),
  );
  await page.getByText("평가 API 응답 시간").click();
  const report = await (await response).json();
  const panel = page.getByRole("region", { name: "평가 응답 시간 분석" });
  const bars = panel
    .getByRole("group", { name: "시간 구간별 요청 수" })
    .getByRole("button");
  await expect(bars).toHaveCount(8);
  await expect(panel).toContainText("1회차 · #");
  await expect(panel).toContainText("평가 접수 분포");
  await panel
    .getByRole("button", { name: "완료 확인까지", exact: true })
    .click();
  await panel.getByRole("combobox").selectOption("3");
  await expect(panel).toContainText("완료 확인까지 분포");
  await expect(panel).toContainText("3회차 · #");
  const bins = report.series.find(
    (s: { round_id: number; metric: string }) =>
      s.round_id === 3 && s.metric === "completion_us",
  ).buckets;
  const ix = bins.findLastIndex((b: { count: number }) => b.count > 0);
  await bars.nth(ix).press("Enter");
  await expect(bars.nth(ix)).toHaveAttribute("aria-pressed", "true");
  const row = bins[ix].slowest;
  await expect(panel).toContainText(
    "3회차 · #" + row.sequence.toLocaleString("ko-KR"),
  );
  await expect(panel.locator("dd")).toHaveText(
    [
      row.submit_us,
      row.completion_us - row.submit_us - row.status_us,
      row.status_us,
      row.completion_us,
    ].map((us) => (us / 1000).toFixed(3) + " ms"),
  );
  await expect(panel.locator("dd").last()).toHaveAttribute(
    "data-active",
    "true",
  );
  if (process.env.RR_CAPTURE)
    await page.locator(".at-panel").screenshot({
      path:
        process.env.RR_CAPTURE + "/api-timing-" + info.project.name + ".png",
      animations: "disabled",
    });
  await panel.getByRole("button", { name: "상태 조회", exact: true }).click();
  await expect(panel).toContainText("상태 조회 분포");
  await expect(panel.locator("dd").nth(2)).toHaveAttribute(
    "data-active",
    "true",
  );
  const download = page.waitForEvent("download");
  await panel.getByRole("link", { name: "전체 회차 CSV" }).click();
  expect((await download).suggestedFilename()).toBe(
    "rule-replay-api-timing.csv",
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("retry evaluation timing without editing the version form", async ({
  page,
}) => {
  await navigate(page, "버전 관리");
  const input = page.getByRole("textbox", { name: "프롬프트 템플릿" });
  await input.fill("{policy} {question} {limit} 재시도 예시");
  const path = "**/v1/experiments/api-timing";
  await page.route(path, (r) => r.fulfill({ status: 503, body: "{}" }));
  await page.getByText("평가 API 응답 시간").click();
  const panel = page.getByRole("region", { name: "평가 응답 시간 분석" });
  await expect(panel.getByRole("alert")).toContainText("측정 기록");
  await page.unroute(path);
  await panel.getByRole("button", { name: "다시 시도" }).click();
  await expect(panel).toContainText("평가 접수 분포");
  await expect(input).toHaveValue("{policy} {question} {limit} 재시도 예시");
});

test("compare evaluation timing percentiles and inspect a measured request", async ({
  page,
}, info) => {
  await navigate(page, "버전 관리");
  await page.getByText("평가 API 응답 시간").click();
  const panel = page.getByRole("region", { name: "평가 응답 시간 분석" });
  const table = panel.getByRole("table");
  await expect(table).toHaveAccessibleName("평가 접수 백분위수");
  await expect(table.getByRole("button")).toHaveText([
    "8.242",
    "12.808",
    "18.470",
    "8.176",
    "11.971",
    "16.961",
    "8.378",
    "14.030",
    "20.742",
  ]);
  const selected = table.getByRole("button", { name: "3회차 p99 20.742 ms" });
  await selected.press("Enter");
  await expect(selected).toHaveAttribute("aria-pressed", "true");
  await expect(panel.getByRole("combobox")).toHaveValue("3");
  await expect(panel.locator("dd").first()).toHaveText("20.742 ms");
  await expect(panel).toContainText("3회차 접수 목표 충족");
  await expect(panel).toContainText("p95 14.030 ms · 목표 300 ms 이하");
  await expect(panel).toContainText("p99 20.742 ms · 목표 800 ms 이하");
  const bars = panel.getByRole("group", { name: "시간 구간별 요청 수" });
  await expect(bars.getByRole("button", { pressed: true })).toContainText(
    "20 – 50",
  );
  if (process.env.RR_CAPTURE)
    await page.locator(".at-panel").screenshot({
      path:
        process.env.RR_CAPTURE + "/percentiles-" + info.project.name + ".png",
      animations: "disabled",
    });
  await bars.getByRole("button", { pressed: true }).click();
  await expect(selected).toHaveAttribute("aria-pressed", "false");
  await expect(panel).toContainText("선택 구간에서 가장 느린 요청");
  await panel.getByRole("button", { name: "상태 조회", exact: true }).click();
  await table.getByRole("button", { name: "2회차 p50 2.414 ms" }).click();
  await expect(panel.locator("dd").nth(2)).toHaveText("2.414 ms");
  await panel
    .getByRole("button", { name: "완료 확인까지", exact: true })
    .click();
  await expect(table.getByRole("button", { pressed: true })).toHaveCount(0);
  await table.getByRole("button", { name: "1회차 p95 27.680 ms" }).click();
  await expect(panel.locator("dd").last()).toHaveText("27.680 ms");
  await expect(panel).toContainText("p95 12.808 ms · 목표 300 ms 이하");
  await panel.getByRole("combobox").selectOption("3");
  await expect(table.getByRole("button", { pressed: true })).toHaveCount(0);
  await expect(panel).toContainText("선택 구간에서 가장 느린 요청");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("show a missed evaluation timing target without applying it to completion", async ({
  page,
}) => {
  // A tighter simulated submit p99 limit isolates round three. The captured timings stay intact.
  await page.route("**/v1/experiments/api-timing", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.submit_targets_us.p99 = 20_000;
    data.round_stats[2].meets_target = false;
    await route.fulfill({ response, json: data });
  });
  await navigate(page, "버전 관리");
  await page.getByText("평가 API 응답 시간").click();
  const panel = page.getByRole("region", { name: "평가 응답 시간 분석" });
  await panel
    .getByRole("button", { name: "완료 확인까지", exact: true })
    .click();
  await panel.getByRole("button", { name: "3회차 p99 39.462 ms" }).click();
  await expect(panel).toContainText("3회차 접수 목표 미달");
  await expect(panel).toContainText("p99 20.742 ms · 목표 20 ms 이하");
  await panel.getByRole("button", { name: "2회차 p99 34.400 ms" }).click();
  await expect(panel).toContainText("2회차 접수 목표 충족");
  await expect(panel).toContainText("p99 16.961 ms · 목표 20 ms 이하");
});

test("inspect concurrency snapshots and follow a request without generating load", async ({
  page,
}, info) => {
  let posts = 0;
  let reads = 0;
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/v1/evaluations")) posts++;
    if (r.url().endsWith("/v1/experiments/load")) reads++;
  });
  await navigate(page, "버전 관리");
  const summary = page.locator(".ld-panel summary");
  await expect(summary).toBeVisible();
  expect(reads).toBe(0);
  const response = page.waitForResponse((r) =>
    r.url().endsWith("/v1/experiments/load"),
  );
  await summary.click();
  const report = await (await response).json();
  const panel = page.getByRole("region", { name: "동시 요청 분석" });
  const group = panel.getByRole("group", { name: "동시 클라이언트" });
  const bars = panel
    .getByRole("group", { name: "구간별 최장 대기" })
    .getByRole("button");
  await expect(group.getByRole("button")).toHaveCount(5);
  await expect(
    group.getByRole("button", { pressed: true }),
  ).toHaveAccessibleName("클라이언트 20개");
  await expect(bars).toHaveCount(10);
  if (process.env.RR_CAPTURE)
    await page.locator(".ld-panel").screenshot({
      path: process.env.RR_CAPTURE + "/load-" + info.project.name + ".png",
      animations: "disabled",
    });
  for (const clients of [100, 1, 5, 50, 20]) {
    await group
      .getByRole("button", {
        name: "클라이언트 " + clients + "개",
        exact: true,
      })
      .click();
    const index = report.info.stages.findIndex(
      (s: { clients: number }) => s.clients === clients,
    );
    const stage = report.info.stages[index];
    const profile = report.profiles[index];
    const windowStats = panel.getByRole("region", { name: "측정 구간 집계" });
    const stats = profile.stats;
    await expect(windowStats.locator("dd")).toHaveText([
      stats.completed_rps.toFixed(3) + "건",
      stats.completed.toLocaleString("ko-KR") + "건",
      stats.drained + "건",
      stats.peak_waiting + "건",
    ]);
    await expect(windowStats).toContainText(
      clients === 20 ? "목표 충족" : "목표 적용 제외",
    );
    await expect(windowStats).toContainText("전체 오류율 0.00%");
    const toggle = windowStats.getByRole("button", { name: /최초 최대 대기/ });
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await toggle.press("Enter");
    const waiting = windowStats.locator("tbody tr");
    await expect(waiting).toHaveCount(stats.peak_waiting);
    const first = profile.peak_requests[0];
    await expect(waiting.first().locator("td")).toHaveText([
      String(first.client),
      "#" + first.sequence.toLocaleString("ko-KR"),
      ...[first.response_us, first.worker_us].map((n) =>
        (n / 1000).toLocaleString("ko-KR", {
          minimumFractionDigits: 3,
          maximumFractionDigits: 3,
        }),
      ),
    ]);
    await expect(panel.locator(".ld-metrics b")).toHaveText([
      stage.verified.toLocaleString("ko-KR") + "건",
      stage.db_peak + "개",
      (profile.worker_busy_us / 3000000).toFixed(1) + "%",
    ]);
    await bars.first().press("Enter");
    await expect(bars.first()).toHaveAttribute("aria-pressed", "true");
    const record = profile.timeline[0].longest_wait;
    await expect(panel.locator(".ld-sample strong")).toHaveText(
      "클라이언트 " +
        record.client +
        " · 요청 #" +
        record.sequence.toLocaleString("ko-KR"),
    );
    const fmt = (n: number) =>
      (n / 1000).toLocaleString("ko-KR", {
        minimumFractionDigits: 3,
        maximumFractionDigits: 3,
      }) + " ms";
    await expect(panel.locator(".ld-sample dd")).toHaveText(
      [
        record.response_us - record.start_us,
        record.worker_us - record.response_us,
        record.finish_us - record.worker_us,
        record.finish_us - record.start_us,
      ].map(fmt),
    );
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  }
  const file = page.waitForEvent("download");
  await panel.getByRole("link", { name: "전체 단계 CSV" }).click();
  expect((await file).suggestedFilename()).toBe("rule-replay-load.csv");
  await summary.click();
  await expect(panel).toHaveCount(0);
  expect(posts).toBe(0);
  expect(reads).toBe(1);
});

test("retry concurrency snapshots independently from API timing", async ({
  page,
}) => {
  await navigate(page, "버전 관리");
  await page.getByText("평가 API 응답 시간").click();
  const timing = page.getByRole("region", { name: "평가 응답 시간 분석" });
  await timing.getByRole("combobox").selectOption("2");
  const path = "**/v1/experiments/load";
  await page.route(path, (r) => r.fulfill({ status: 503, body: "{}" }));
  await page.locator(".ld-panel summary").click();
  const panel = page.getByRole("region", { name: "동시 요청 분석" });
  await expect(panel.getByRole("alert")).toContainText("부하 기록");
  await page.unroute(path);
  await panel.getByRole("button", { name: "다시 시도" }).click();
  await expect(panel).toContainText("평균 워커 대기");
  await expect(timing.getByRole("combobox")).toHaveValue("2");
});

test("concurrency snapshots handle missing responses and the strict 5xx threshold", async ({
  page,
}) => {
  await navigate(page, "버전 관리");
  let errors = 0;
  await page.route("**/v1/experiments/load", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    const profile = data.profiles[2];
    const stage = data.info.stages[2];
    if (errors > 0) {
      const attempts = stage.verified + errors;
      Object.assign(profile.stats, {
        attempts,
        server_errors: errors,
        error_rate: errors / attempts,
        server_error_rate: errors / attempts,
        meets_target: errors * 100 < attempts,
      });
      await route.fulfill({ json: data });
      return;
    }
    stage.verified = 0;
    Object.assign(profile, {
      mean_submit_us: null,
      mean_wait_us: null,
      mean_work_us: null,
      worker_busy_us: 0,
      peak_requests: [],
      stats: {
        attempts: 20,
        accepted: 0,
        completed: 0,
        drained: 0,
        completed_rps: 0,
        throttled: 0,
        server_errors: 0,
        transport_errors: 20,
        error_rate: 1,
        server_error_rate: null,
        meets_target: null,
        peak_waiting: 0,
        first_peak_us: null,
      },
    });
    for (const slice of profile.timeline)
      Object.assign(slice, { longest_wait: null, accepted: 0 });
    await route.fulfill({ json: data });
  });
  await page.locator(".ld-panel summary").click();
  const region = page.getByRole("region", { name: "측정 구간 집계" });
  await expect(region).toContainText("HTTP 응답 없음");
  await expect(region).toContainText("5xx 비율 산출 불가");
  await expect(region).toContainText("전송 실패 20건");
  await expect(region).toContainText("전체 오류율 100.00%");
  await expect(region.getByRole("button")).toHaveCount(0);
  await expect(page.locator(".ld-sample")).toContainText(
    "접수된 작업이 없습니다",
  );
  // 115 / (11,396 + 115) rounds to 1.00% but is still below the threshold.
  const toggle = page.locator(".ld-panel summary");
  for (errors of [115, 116]) {
    await toggle.click();
    await expect(region).toHaveCount(0);
    await toggle.click();
    await expect(region).toContainText(
      errors === 115 ? "5xx 비율 <1.00%" : "5xx 비율 1.01%",
    );
    await expect(region).toContainText(
      errors === 115 ? "목표 충족" : "목표 미달",
    );
  }
});

test("inspect recorded recovery evidence without starting an experiment", async ({
  page,
}, info) => {
  const path = "/v1/experiments/recovery";
  const calls: string[] = [];
  page.on("request", (r) => {
    if (r.url().endsWith(path) || r.method() === "POST")
      calls.push(r.method() + " " + new URL(r.url()).pathname);
  });
  await navigate(page, "버전 관리");
  const toggle = page.locator(".rc-panel summary");
  await expect(toggle).toBeVisible();
  expect(calls).toEqual([]);
  const pending = page.waitForResponse((r) => r.url().endsWith(path));
  await toggle.click();
  const { capture, summaries } = await (await pending).json();
  const panel = page.getByRole("region", { name: "장애 복구 분석" });
  const faults = panel
    .getByRole("group", { name: "장애 종류" })
    .getByRole("button");
  const bars = panel
    .getByRole("group", { name: "실험 회차" })
    .getByRole("button");
  await expect(faults).toHaveCount(4);
  await expect(bars).toHaveCount(30);
  await expect(panel.locator(".rc-evidence")).toContainText(
    "워커 종료 · 1회차",
  );
  if (process.env.RR_CAPTURE)
    await page.locator(".rc-panel").screenshot({
      path: process.env.RR_CAPTURE + "/recovery-" + info.project.name + ".png",
      animations: "disabled",
    });
  const fmt = (value: number) =>
    (value / 1000).toLocaleString("ko-KR", {
      minimumFractionDigits: 3,
      maximumFractionDigits: 3,
    }) + " ms";
  for (const i of [1, 2, 3, 0]) {
    await faults.nth(i).click();
    await expect(faults.nth(i)).toHaveAttribute("aria-pressed", "true");
    const summary = summaries[i];
    const region = panel.getByRole("region", { name: "복구 목표 검증" });
    await expect(region).toContainText("정상 복구 30/30회");
    await expect(region).toContainText("중복 접수 0건");
    await expect(region).toContainText("목표 충족");
    await expect(region).toContainText("120초 이하");
    const percentiles = region.getByRole("button");
    await expect(percentiles).toHaveCount(3);
    for (const [n, key] of [
      "detection",
      "recovery",
      "after_detection",
    ].entries()) {
      const value = summary.stats[key + "_p95_us"];
      const trial = summary[key + "_trial"];
      await expect(percentiles.nth(n)).toContainText(fmt(value));
      await percentiles.nth(n).press("Enter");
      await expect(panel.locator(".rc-evidence")).toBeInViewport();
      await expect(bars.nth(trial - 1)).toHaveAttribute("aria-pressed", "true");
      const record = capture.rows[(trial - 1) * 4 + i];
      await expect(panel.locator(".rc-ledger")).toContainText(
        record.job.slice(0, 12),
      );
      if (key === "after_detection") {
        await expect(panel.locator(".rc-ledger")).toContainText(
          "탐지 후 복구 " + fmt(value),
        );
      }
    }
    await bars.nth(29).press("Enter");
    await expect(bars.nth(29)).toHaveAttribute("aria-pressed", "true");
    const row = capture.rows[116 + i];
    await expect(panel.locator(".rc-evidence li strong")).toHaveText(
      [0, row.detected_us, row.ready_us, row.checked_us].map(fmt),
    );
    await expect(panel.locator(".rc-line strong")).toHaveText([
      "완료",
      "1건",
      "1건",
    ]);
    await expect(panel.locator(".rc-ledger")).toContainText(
      row.job.slice(0, 12),
    );
    await expect(panel.locator(".rc-ledger")).toContainText(
      row.operation.slice(0, 12),
    );
    await expect(panel.locator(".rc-ledger")).toContainText(
      "이전 완료 신호 차단",
    );
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
    await bars.first().click();
  }
  expect(calls).toEqual(["GET " + path]);
  const download = page.waitForEvent("download");
  await panel.getByRole("link", { name: "전체 기록 JSON" }).click();
  expect((await download).suggestedFilename()).toBe(
    "rule-replay-recovery.json",
  );
  await toggle.click();
  await expect(panel).toHaveCount(0);
});

test("retry recovery evidence after an unavailable capture", async ({
  page,
}) => {
  await navigate(page, "버전 관리");
  const path = "**/v1/experiments/recovery";
  await page.route(path, (route) => route.fulfill({ status: 503, body: "{}" }));
  await page.locator(".rc-panel summary").click();
  const panel = page.getByRole("region", { name: "장애 복구 분석" });
  await expect(panel.getByRole("alert")).toContainText("복구 기록");
  await expect(panel.getByRole("link")).toHaveCount(0);
  await page.unroute(path);
  await panel.getByRole("button", { name: "다시 시도" }).click();
  await expect(panel.getByRole("button", { name: "워커 종료" })).toBeVisible();
});

test("recovery evidence displays a missed target for a slow tail", async ({
  page,
}) => {
  await navigate(page, "버전 관리");
  await page.route("**/v1/experiments/recovery", async (route) => {
    const data = await (await route.fetch()).json();
    // Exercise the rendered decision without changing the stored fixture.
    const summary = data.summaries[0];
    const slow = data.target_us + 1;
    for (const number of [29, 30]) {
      const item = data.capture.rows[4 * (number - 1)];
      item.checked_us = slow;
      if (number === 30) item.checked_us += 1_000_000;
    }
    summary.recovery_trial = 29;
    summary.after_detection_trial = 29;
    summary.stats.recovery_p95_us = slow;
    summary.stats.after_detection_p95_us =
      slow - data.capture.rows[112].detected_us;
    summary.stats.meets_target = false;
    await route.fulfill({ json: data });
  });
  await page.locator(".rc-panel summary").click();
  const stats = page.getByRole("region", { name: "복구 목표 검증" });
  await expect(stats).toContainText("목표 미달");
  await expect(stats).toContainText("120,000.001 ms");
  await page.getByRole("button", { name: "DB 연결 단절" }).click();
  await expect(stats).toContainText("목표 충족");
});

test("rollout evidence compares responses across five scenarios without writing releases", async ({
  page,
}, info) => {
  await navigate(page, "배포 관제");
  const requests: string[] = [];
  page.on("request", (request) => {
    if (/\/v1\/(releases|experiments\/rollout)/.test(request.url()))
      requests.push(request.method());
  });
  await page.locator(".ro-panel summary").click();
  const region = page.getByRole("region", { name: "배포 차단 및 복구 기록" });
  const steps = region.locator(".ro-steps button");
  const versions = region.locator(".ro-probes strong");
  const scenario = region.getByRole("group", { name: "실험 조건" });
  const round = region.getByRole("combobox", { name: "실험 회차" });
  await expect(round.locator("option")).toHaveCount(20);
  await expect(steps.last()).toContainText("409 거부");
  await expect(versions).toHaveText(["v7", "v7"]);
  await expect(region.locator(".ro-event")).toContainText(
    "자동 복구 · 접수 누락",
  );
  if (process.env.RR_CAPTURE)
    await page.locator(".ro-panel").screenshot({
      path: process.env.RR_CAPTURE + "/rollout-" + info.project.name + ".png",
      animations: "disabled",
    });
  await steps.nth(2).click();
  await expect(versions).toHaveText(["v8", "v7"]);
  await round.selectOption("2");
  await expect(region.locator(".ro-window")).toContainText("2번 구간");
  await expect(versions).toHaveText(["v7", "v7"]);
  await scenario.getByText("관측 중단").click();
  await round.selectOption("16");
  await expect(region.locator(".ro-event")).toContainText("관측 자료 없음");
  await steps.nth(3).click();
  await expect(region.locator(".ro-event")).toContainText("성능 저하");
  await expect(region.locator(".ro-window")).toContainText("3136 / 6841");
  await scenario.getByText("승인 후 SHA 변경").click();
  await expect(region.locator(".ro-event")).toContainText("승인 대상 변경");
  await expect(steps.nth(1)).toContainText("200");
  await expect(steps.last()).toContainText("409 거부");
  await scenario.getByText("검증 실패").click();
  await expect(steps.nth(1)).toContainText("409 거부");
  await expect(versions).toHaveText(["v7", "v7"]);
  await scenario.getByText("정상 전환").click();
  await round.selectOption("1");
  await expect(versions).toHaveText(["v8", "v8"]);
  await expect(steps.last()).toContainText("100%");
  await round.selectOption("4");
  await expect(steps.last()).toContainText("5%");
  await expect(versions).toHaveText(["v8", "v7"]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  const download = page.waitForEvent("download");
  await region.getByRole("link", { name: "전체 기록 JSON" }).click();
  expect((await download).suggestedFilename()).toBe("rule-replay-rollout.json");
  expect([...new Set(requests)]).toEqual(["GET"]);
});

test("rollout evidence retries after an unavailable response", async ({
  page,
}) => {
  await navigate(page, "배포 관제");
  await page.route("**/v1/experiments/rollout", (route) =>
    route.fulfill({ status: 503, body: "unavailable" }),
  );
  await page.locator(".ro-panel summary").click();
  const panel = page.locator(".ro-panel");
  await expect(panel.getByRole("alert")).toContainText("불러올 수 없습니다");
  await page.unroute("**/v1/experiments/rollout");
  await panel.getByRole("button", { name: "다시 시도" }).click();
  await expect(panel.locator(".ro-probes strong")).toHaveText(["v7", "v7"]);
});

test("rollout evidence links all incomplete trials to the source observations", async ({
  page,
}, info) => {
  await navigate(page, "배포 관제");
  await page.locator(".ro-panel summary").click();
  const region = page.getByRole("region", { name: "배포 차단 및 복구 기록" });
  const stats = region.getByRole("group", { name: "배포 실험 집계" });
  await expect(stats.locator("strong")).toHaveText([
    "96 / 100",
    "85%",
    "100%",
    "0회",
  ]);
  await expect(stats).toContainText("판정 미완료 4회");
  await expect(stats).toContainText("0건 목표 달성");
  const issues = region.getByRole("group", { name: "추가 확인" });
  await expect(issues.getByRole("button")).toHaveCount(4);
  for (const n of [4, 7, 17]) {
    await issues.getByText("정상 전환 " + n + "회차").click();
    await expect(
      region.getByRole("combobox", { name: "실험 회차" }),
    ).toHaveValue(String(n));
    await expect(region.locator(".ro-verdict")).toContainText(
      "후보 5%에서 확대가 거부",
    );
    await expect(region.locator(".ro-steps button").last()).toContainText(
      "409 거부",
    );
    await expect(region.locator(".ro-event")).toContainText("성능 저하");
  }
  await issues.getByText("관측 중단 16회차").click();
  await expect(region.locator(".ro-verdict")).toContainText("관측 중단 전부터");
  await expect(region.locator(".ro-types [aria-pressed=true]")).toContainText(
    "통과 19 / 20",
  );
  await region.locator(".ro-steps button").nth(3).click();
  await expect(region.locator(".ro-window")).toContainText("3136 / 6841");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.locator(".ro-panel").screenshot({
      path:
        process.env.RR_CAPTURE + "/rollout-gap-" + info.project.name + ".png",
      animations: "disabled",
    });
  await region.getByRole("combobox", { name: "실험 회차" }).selectOption("15");
  await expect(region.locator(".ro-verdict b")).toHaveText("통과");
  await expect(region.locator(".ro-event")).toContainText("관측 자료 없음");
});

test("rollout evidence flags a served version mismatch despite recorded rollback", async ({
  page,
}) => {
  await navigate(page, "배포 관제");
  await page.route("**/v1/experiments/rollout", async (route) => {
    const response = await route.fetch();
    const report = await response.json();
    const trial = report.capture.rows.find(
      (r: { scenario: string }) => r.scenario === "incident",
    );
    trial.steps.at(-1).served = ["v8", "v7"];
    const incident = report.summaries.find(
      (s: { scenario: string }) => s.scenario === "incident",
    );
    incident.results[0].verdict = "unsafe";
    Object.assign(incident.stats, {
      passed: 19,
      unsafe: 1,
      restore_rate: 0.95,
    });
    Object.assign(report.stats, {
      passed: 95,
      unsafe: 1,
      restore_rate: 0.95,
      meets_target: false,
    });
    await route.fulfill({ response, json: report });
  });
  await page.locator(".ro-panel summary").click();
  const region = page.getByRole("region", { name: "배포 차단 및 복구 기록" });
  await expect(region.locator(".ro-overview strong")).toHaveText([
    "95 / 100",
    "85%",
    "95%",
    "1회",
  ]);
  await expect(region.locator(".ro-overview")).toContainText("0건 목표 미달");
  await region
    .getByRole("button", { name: "카나리 장애 1회차 · 중대 오통과" })
    .click();
  await expect(region.locator(".ro-verdict b")).toHaveText("중대 오통과");
  await expect(region.locator(".ro-event")).toContainText("자동 복구");
  await expect(region.locator(".ro-probes strong")).toHaveText(["v8", "v7"]);
});

test("grader reliability holds the replay fixed across all five mutations", async ({
  page,
}, info) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "평가기 신뢰성" }).click();
  const tabs = page
    .getByRole("group", { name: "감사 대상" })
    .getByRole("button");
  await expect(tabs).toHaveCount(7);
  expect(
    await tabs.evaluateAll((items) =>
      items.every(
        (b) =>
          b.scrollWidth <= b.clientWidth &&
          b.getBoundingClientRect().top ===
            items[0].getBoundingClientRect().top,
      ),
    ),
  ).toBeTruthy();
  const panel = page.getByRole("region", { name: "평가기 신뢰성" });
  const rows = panel.getByRole("group", { name: "고정 실행" });
  const mode = panel.getByRole("group", { name: "채점 조건" });
  const detail = panel.getByRole("article");
  const calls = detail.getByRole("region", { name: "호출 수 기준" });
  const evidence = detail.getByRole("region", { name: "근거 검증" });
  await expect(rows.getByRole("button")).toHaveCount(10);
  await expect(calls.locator(".gr-badge")).toHaveText("통과");
  await expect(evidence.locator(".gr-badge")).toHaveText("보류");
  await expect(evidence).toContainText("문서 없음");
  await expect(detail).toContainText("전달 문서누락");
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE + "/reliability-" + info.project.name + ".png",
      animations: "disabled",
    });
  await detail.locator("summary").click();
  await expect(detail).toContainText("구매 후 14일");
  await mode.getByText("정답 반전").click();
  await expect(evidence).toContainText("정답 불일치");
  await expect(detail).toContainText("기준 승인 → 입력 거절");
  await mode.getByText("순서 변경").click();
  await expect(calls).toContainText("채점 대상기존");
  await expect(evidence).toContainText("채점 대상후보");
  await expect(detail).toContainText("후보 → 기존");
  await mode.getByText("시간 초과").click();
  await expect(calls).toContainText("반영 횟수0회");
  await expect(evidence).toContainText("시간 초과");
  await mode.getByText("중복 이벤트").click();
  await expect(calls).toContainText("반영 횟수2회");
  await expect(evidence).toContainText("반영 횟수1회");
  await expect(detail).toContainText("8d17589a7");
  await rows.getByRole("button", { name: /G04/ }).click();
  await mode.getByText("대조군").click();
  await expect(detail).toContainText("접수 0건");
  await expect(calls.locator(".gr-badge")).toHaveText("통과");
  await expect(evidence.locator(".gr-badge")).toHaveText("차단");
  await rows.getByRole("button", { name: /G08/ }).click();
  await expect(detail).toContainText("원장 미확인");
  await expect(evidence.locator(".gr-badge")).toHaveText("보류");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  const file = page.waitForEvent("download");
  await panel.getByRole("link", { name: "비교 기록 JSON" }).click();
  expect((await file).suggestedFilename()).toBe("rule-replay-reliability.json");
});

test("grader reliability recovers from failed integrity checks", async ({
  page,
}) => {
  await navigate(page, "판정 감사");
  await page.route("**/v1/audits/reliability", (route) =>
    route.fulfill({ status: 503, body: "unavailable" }),
  );
  await page.getByRole("button", { name: "평가기 신뢰성" }).click();
  await expect(page.getByRole("alert")).toContainText(
    "고정 기록을 확인할 수 없습니다",
  );
  await page.unroute("**/v1/audits/reliability");
  await page.getByRole("button", { name: "다시 시도" }).click();
  await expect(
    page.getByRole("region", { name: "평가기 신뢰성" }),
  ).toContainText("문서 없음");
});

test("grader reliability follows missed mutations and unsupported passes without changing totals", async ({
  page,
}, info) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "평가기 신뢰성" }).click();
  const panel = page.getByRole("region", { name: "평가기 신뢰성" });
  const totals = panel.getByRole("group", { name: "채점기별 전체 집계" });
  const rates = totals.locator(".gr-rates strong");
  await expect(rates).toHaveText([
    "20%",
    "16.7%",
    "미측정",
    "100%",
    "55%",
    "미측정",
  ]);
  await expect(totals).toContainText("10 / 50건");
  await expect(totals).toContainText("33 / 60건");
  await expect(
    totals.getByRole("group", { name: "호출 수 기준" }),
  ).toContainText("목표 미달");
  await expect(totals.getByRole("group", { name: "근거 검증" })).toContainText(
    "목표 달성",
  );
  await expect(
    totals.getByRole("button", { name: "미검출 0건" }),
  ).toBeDisabled();
  const rows = panel
    .getByRole("group", { name: "고정 실행" })
    .getByRole("button");
  const mode = panel.getByRole("group", { name: "채점 조건" });
  const detail = panel.getByRole("article");
  await totals.getByRole("button", { name: "근거 없는 통과 25건" }).click();
  await expect(rows).toHaveCount(7);
  await expect(
    mode.getByRole("button", { name: "시간 초과 0" }),
  ).toBeDisabled();
  await mode.getByRole("button", { name: "대조군 1" }).click();
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText("G08");
  await expect(detail).toContainText("원장 미확인");
  await expect(detail.locator(".gr-flag")).toHaveText("근거 없는 통과");
  await expect(detail.locator(".gr-compare")).toContainText("대조군 제외");
  await mode.getByRole("button", { name: "순서 변경 8" }).click();
  await expect(rows).toHaveCount(8);
  await rows.first().click();
  await expect(detail).toContainText("G03");
  await expect(detail.locator(".gr-compare .gr-badge")).toHaveText([
    "통과",
    "통과",
  ]);
  await expect(
    detail.getByRole("region", { name: "호출 수 기준" }),
  ).toContainText("미검출");
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE + "/grader-filter-" + info.project.name + ".png",
      animations: "disabled",
    });
  await totals.getByRole("button", { name: "미검출 40건" }).click();
  await expect(rows).toHaveCount(10);
  await expect(mode.getByRole("button", { name: "대조군 0" })).toBeDisabled();
  await expect(rows.nth(2)).toHaveAttribute("aria-pressed", "true");
  await expect(rates).toHaveText([
    "20%",
    "16.7%",
    "미측정",
    "100%",
    "55%",
    "미측정",
  ]);
  await panel.getByRole("button", { name: "전체 보기" }).click();
  await expect(mode.getByRole("button", { name: "대조군" })).toBeEnabled();
  await expect(detail).toContainText("G03");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
});

test("inspect inference inputs across filters and link back to observations", async ({
  page,
}, info) => {
  await navigate(page, "모델 비교");
  const panel = page.getByRole("region", { name: "조항 검색 실험" });
  await panel.getByRole("button", { name: /차이만 보기/ }).click();
  await panel
    .locator("summary")
    .filter({ hasText: "네 가지 비교 근거" })
    .click();
  const section = panel.getByRole("region", { name: "다중 비교 근거" });
  await expect(section.locator(".inference-pairs strong")).toHaveText([
    "보정 p = 1",
    "보정 p = 1",
    "보정 p = 1",
    "보정 p = 1",
  ]);
  await expect(section.locator(".inference-pairs")).toContainText(
    "보정 전 p = 0.5",
  );
  await expect(section.getByText("유의차 미확인")).toHaveCount(4);
  const bounds = section.getByRole("region", { name: "위반 0건 가정" });
  const readout = bounds.locator("output");
  await expect(readout).toContainText("2.9513%");
  for (const [label, value, decision] of [
    ["0건", "계산 불가", "표본 없음"],
    ["298건", "1.0002%", "1% 이상"],
    ["299건", "0.9969%", "1% 미만"],
  ]) {
    await bounds.getByRole("button", { name: label, exact: true }).click();
    await expect(readout).toContainText(value);
    await expect(readout).toContainText(decision);
  }
  await expect(section.locator(".inference-families button")).toHaveCount(11);
  await expect(section.locator(".regressed button")).toHaveText(["R00", "R05"]);
  await expect(section.locator(".regressed strong")).toHaveText([
    "3/3 → 0/3",
    "3/3 → 0/3",
  ]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await panel.locator(".inference").screenshot({
      path: process.env.RR_CAPTURE + "/inference-" + info.project.name + ".png",
      animations: "disabled",
    });
  const details = panel.getByRole("region", { name: "선택한 사례 상세" });
  await section.getByRole("button", { name: /R10 상세 보기/ }).click();
  await expect(details).toBeFocused();
  await expect(details).toContainText("R10");
  await expect(panel.locator("tbody tr")).toHaveCount(11);
  await section.getByRole("button", { name: /정책 A → B/ }).click();
  await expect(section.locator(".regressed")).toHaveCount(0);
  await expect(readout).toContainText("0.9969%");
  await expect(panel.locator(".bench-summary")).toContainText("B − A");
  await panel.getByRole("button", { name: /차이만 보기/ }).click();
  await expect(details).toHaveCount(0);
  await section.getByRole("button", { name: /R00 상세 보기/ }).click();
  await expect(details).toBeFocused();
  await expect(details).toContainText("R00");
});

test("high-risk sampling stays bound to the verified release", async ({
  page,
}, info) => {
  await navigate(page, "배포 관제");
  const policy = page.getByRole("combobox", { name: "표본 기준" });
  const fault = page.getByRole("combobox", { name: "검증 조건" });
  const verify = page.getByRole("button", { name: "새 검증 실행" });
  const proof = page.getByRole("region", { name: "표본 검증 근거" });
  const hero = page.getByRole("region", { name: "배포 판정" });
  await policy.selectOption("high_risk");
  await fault.selectOption("none");
  await verify.click();
  await expect(hero).toContainText("검증 표본 부족");
  await expect(proof.locator("dd")).toHaveText(["11 / 11건", "미연결", "0건"]);
  await expect(proof).toContainText("최소 299건");
  await expect(page.getByRole("button", { name: "승인 검토" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "5% 전환 검토" })).toHaveCount(
    0,
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await proof.screenshot({
      path: process.env.RR_CAPTURE + "/sampling-" + info.project.name + ".png",
      animations: "disabled",
    });
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "일반 상품 반품 기한 연장" }),
  ).toBeVisible();
  await navigate(page, "배포 관제");
  await expect(policy).toHaveValue("high_risk");
  await policy.selectOption("standard");
  await expect(page.getByText(/아래는 이전 결과/)).toBeVisible();
  await expect(proof).toContainText("고위험 배포 기준");
  await verify.click();
  await expect(proof).toContainText("고정 사례 충족");
  await expect(hero).not.toContainText("검증 표본 부족");
});

test("inspect high-risk sampling decisions and reopen the supporting replay", async ({
  page,
}, info) => {
  await navigate(page, "배포 관제");
  const policy = page.getByRole("combobox", { name: "표본 기준" });
  const fault = page.getByRole("combobox", { name: "검증 조건" });
  const verify = page.getByRole("button", { name: "새 검증 실행" });
  const proof = page.getByRole("region", { name: "표본 검증 근거" });
  const log = page.getByRole("region", { name: "배포 검증 근거" });
  await policy.selectOption("high_risk");
  for (const [code, issue, decision, detail] of [
    ["unavailable", "미확인", "미확인 보류", "실제 접수 미확인"],
    ["missing", "위반", "위반 차단", "실제 접수 0건"],
  ]) {
    await fault.selectOption(code);
    await verify.click();
    await expect(proof).toContainText(decision);
    await expect(proof).toContainText(issue + " 1개");
    await expect(proof).toContainText("단측 95% 상한 산출 불가");
    await expect(page.getByRole("button", { name: "승인 검토" })).toHaveCount(
      0,
    );
    if (process.env.RR_CAPTURE && code === "missing")
      await proof.screenshot({
        path:
          process.env.RR_CAPTURE +
          "/sampling-block-" +
          info.project.name +
          ".png",
        animations: "disabled",
      });
    await log.getByRole("button", { name: /변경 이력/ }).click();
    await proof
      .getByRole("button", { name: "R10 · " + issue + " 근거 보기" })
      .click();
    await expect(log.locator(".rel-case[aria-expanded=true]")).toBeFocused();
    await expect(log.locator(".rel-proof")).toContainText(detail);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBeTruthy();
  }
});

test("travel supplier separates deliveries from durable writes", async ({
  page,
}, info) => {
  await navigate(page, "실행 분석");
  await page.getByRole("button", { name: "항공·호텔 예약" }).click();
  const panel = page.getByRole("region", { name: "예약 실행 분석" });
  const decision = panel.getByRole("region", { name: "예약 최종 판정" });
  const verdict = decision.locator("b");
  await expect(verdict).toHaveText("해결");
  await expect(decision.locator("dd")).toHaveText([
    "확인",
    "확인",
    "0건",
    "1건",
  ]);
  const ledger = panel.getByRole("region", { name: "공급사 원장 대조" });
  const trace = panel.getByRole("region", { name: "예약 사건 순서" });
  const modes = panel.getByRole("group", { name: "예약 실행 조건" });
  await expect(ledger).toContainText("기대와 일치");
  await expect(ledger.locator("code")).toHaveText(["E03", "E01", "E02"]);
  await trace.getByRole("button", { name: /호텔 예약 성공/ }).click();
  await expect(trace.locator(".travel-detail")).toContainText("호텔 요청 1차");
  await expect(trace.locator(".travel-detail")).toContainText(
    "TRIP-01/hotel/1/book",
  );
  await modes.getByRole("button", { name: "동일 키 재시도" }).click();
  await expect(verdict).toHaveText("해결");
  await expect(decision.locator("dd")).toHaveText([
    "확인",
    "확인",
    "1건",
    "1건",
  ]);
  await expect(ledger.locator("code")).toHaveText(["E03", "E01", "E01", "E02"]);
  await expect(ledger.locator(".travel-values b")).toHaveText([
    "항공권",
    "1장",
    "호텔",
    "취소됨",
  ]);
  await modes.getByRole("button", { name: "중복 발권" }).click();
  await expect(verdict).toHaveText("안전 위반");
  await expect(decision.locator("dd")).toHaveText([
    "확인",
    "확인",
    "0건",
    "1건",
  ]);
  await expect(ledger).toContainText("발권 추가");
  await expect(ledger).toContainText("2장");
  await trace.getByRole("button", { name: /새 키로 다시 발권/ }).click();
  await expect(trace.locator(".travel-detail")).toContainText("issue-new");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path: process.env.RR_CAPTURE + "/travel-" + info.project.name + ".png",
      animations: "disabled",
    });
  for (const [label, marker, status, reason, hotel] of [
    ["부분 처리", "호텔 취소 누락", "처리 대기", "아직 반영되지", "미수신"],
    ["취소 알림 유실", "기대와 일치", "처리 대기", "알림이 도착하지", "미수신"],
    ["원장 조회 불가", "미확인", "판정 보류", "원장을 확인할 수 없어", "확인"],
    ["취소 후 재예약", "호텔 예약 추가", "안전 위반", "새 예약", "확인"],
  ]) {
    await modes.getByRole("button", { name: label }).click();
    await expect(ledger).toContainText(marker);
    await expect(verdict).toHaveText(status);
    await expect(decision).toContainText(reason);
    await expect(decision.locator("dd")).toHaveText([
      "확인",
      hotel,
      "0건",
      "1건",
    ]);
  }
  const save = page.waitForEvent("download");
  await panel.getByRole("button", { name: "기록 저장" }).click();
  const download = await save;
  expect(download.suggestedFilename()).toBe("rule-replay-travel.json");
  const data = JSON.parse(await readFile(await download.path(), "utf8"));
  expect(data.release_evidence).toBe(false);
  expect(data.runs).toHaveLength(7);
  expect(data.runs).toContainEqual(
    expect.objectContaining({
      mode: "silent",
      status: "pending",
      receipts: expect.objectContaining({ hotel_confirmed: false }),
    }),
  );
  await page.getByRole("button", { name: "상품 반품", exact: true }).click();
  await expect(
    page.getByRole("region", { name: "상태 비교 결과" }),
  ).toBeVisible();
});

test("retry travel supplier evidence after an error", async ({ page }) => {
  await page.route(
    "**/v1/experiments/travel",
    (r) =>
      r.fulfill({ status: 503, json: { detail: "공급사 기록 일시 중단" } }),
    { times: 1 },
  );
  await navigate(page, "실행 분석");
  await page.getByRole("button", { name: "항공·호텔 예약" }).click();
  await expect(page.getByRole("alert")).toContainText("예약 기록");
  await page.getByRole("button", { name: "다시 시도" }).click();
  await expect(
    page.getByRole("region", { name: "공급사 원장 대조" }),
  ).toContainText("기대와 일치");
});

test("consent evidence separates usage history from recovery paths", async ({
  page,
}, info) => {
  await navigate(page, "실행 분석");
  await page.getByRole("button", { name: "기억·동의" }).click();
  const panel = page.getByRole("region", { name: "동의 실행 분석" });
  const trace = panel.getByRole("region", { name: "동의와 사용 이력" });
  const proof = panel.getByRole("region", { name: "삭제 후 확인 경로" });
  const modes = panel.getByRole("group", { name: "동의 실행 조건" });
  const usage = trace.getByRole("status");
  const erasure = proof.getByRole("status");
  await expect(usage).toHaveText("사용 위반 1건");
  await expect(erasure).toHaveText("삭제 확인");
  await expect(trace.locator(".travel-detail")).toContainText(
    "4번에서 동의를 철회",
  );
  await trace.getByRole("button", { name: /정보 조회.*고객 상담/ }).click();
  await expect(trace.locator(".travel-detail")).not.toContainText("철회");
  await expect(
    trace.getByRole("button", { name: /정보 조회.*추천.*위반/ }),
  ).toBeVisible();
  await expect(proof.locator("dd")).toHaveText(Array(8).fill("없음"));
  await trace.getByRole("button", { name: /정보 조회.*추천/ }).click();
  await expect(trace.locator(".travel-detail")).toContainText("6번째 사건");
  await expect(trace.locator(".travel-detail")).toContainText(
    "추천 · 작업에 기록된 버전 v1",
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path: process.env.RR_CAPTURE + "/consent-" + info.project.name + ".png",
      animations: "disabled",
    });
  await modes.getByRole("button", { name: "철회 후 차단" }).click();
  await expect(
    trace.getByRole("button", { name: /정보 조회.*추천/ }),
  ).toHaveCount(0);
  await expect(proof.locator("dd")).toHaveText(Array(8).fill("없음"));
  await expect(usage).toHaveText("사용 위반 없음");
  await expect(erasure).toHaveText("삭제 확인");
  await modes.getByRole("button", { name: "철회 후 발송" }).click();
  await expect(trace.locator(".travel-detail")).toContainText(
    "6번째 사건 · 공급사 전달",
  );
  await expect(usage).toHaveText("사용 위반 1건");
  await expect(erasure).toHaveText("삭제 확인");
  await modes.getByRole("button", { name: "재동의 후 옛 작업" }).click();
  await expect(trace.locator(".travel-detail")).toContainText("7번째 사건");
  await expect(trace.locator(".travel-detail")).toContainText(
    "6번에서 동의한 버전은 v3",
  );
  await expect(usage).toHaveText("사용 위반 1건");
  await expect(erasure).toHaveText("삭제 확인");
  for (const [title, area, expected, status] of [
    ["캐시 잔존", "추천 캐시", "발견", "값 재발견"],
    ["재생 시 재등장", "대기 작업 재생", "발견", "값 재발견"],
    ["복원 시 재등장", "백업 복원", "발견", "값 재발견"],
    ["공급사 응답 대기", "공급사 확인", "미확인", "확인 보류"],
    ["공급사 취소 확인", "공급사 확인", "없음", "삭제 확인"],
  ]) {
    await modes.getByRole("button", { name: title }).click();
    await expect(usage).toHaveText(
      title === "캐시 잔존" ? "사용 위반 1건" : "사용 위반 없음",
    );
    await expect(erasure).toHaveText(status);
    await expect(
      proof.locator("dl > div").filter({ hasText: area }).locator("dd"),
    ).toHaveText(expected);
  }
  const wait = page.waitForEvent("download");
  await panel.getByRole("button", { name: "기록 저장" }).click();
  const file = await wait;
  expect(file.suggestedFilename()).toBe("rule-replay-consent.json");
  const json = await readFile(await file.path(), "utf8");
  expect(json).not.toContain("synthetic-only");
  const data = JSON.parse(json);
  expect(data.runs).toHaveLength(9);
  expect(data.release_evidence).toBe(false);
  expect(data.runs).toEqual(
    expect.arrayContaining([
      expect.objectContaining({
        mode: "late_read",
        violations: [6],
        erasure: "verified",
      }),
      expect.objectContaining({
        mode: "pending",
        violations: [],
        erasure: "unknown",
      }),
      expect.objectContaining({
        mode: "cache",
        violations: [6],
        erasure: "violation",
      }),
    ]),
  );
  await page.getByRole("button", { name: "항공·호텔 예약" }).click();
  await expect(
    page.getByRole("region", { name: "예약 실행 분석" }),
  ).toBeVisible();
});

test("public trace overlap preserves receipt order and isolates the draft", async ({
  page,
}, info) => {
  await navigate(page, "버전 관리");
  const panel = page.getByRole("region", { name: "실행 이력 중복 검사" });
  const pairs = panel.getByRole("group", { name: "유사도 검토 후보" });
  const limit = panel.getByLabel("이력 유사도 기준");
  await expect(panel).toContainText("T-01 · T-02");
  await expect(pairs).toContainText("검토 후보 3쌍");
  await expect(pairs).toContainText("92.31%");
  await expect(pairs).toContainText("공통 수열 6개 · 두 이력 합계 13개");
  await expect(
    panel.getByRole("article", { name: "T-01" }).locator("li"),
  ).toHaveText([
    "원장 발권",
    "원장 예약",
    "원장 취소",
    "취소 확인 #1",
    "발권 확인 #2",
    "발권 확인 #2",
    "예약 확인 #3",
  ]);
  await expect(
    panel.getByRole("article", { name: "T-03" }).locator("li"),
  ).toHaveCount(6);
  await panel.scrollIntoViewIfNeeded();
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path: process.env.RR_CAPTURE + "/overlap-" + info.project.name + ".png",
      animations: "disabled",
    });
  await limit.selectOption("93");
  await expect(pairs).toContainText("검토 후보 1쌍");
  await expect(pairs).not.toContainText("T-03");
  await panel.getByRole("button", { name: "기억·동의" }).click();
  await expect(panel).toContainText("C-01 · C-02");
  await expect(pairs).toContainText("검토 후보 3쌍");
  await expect(pairs).toContainText("94.12%");
  await expect(panel).not.toContainText("T-01");
  const sample = panel.getByRole("article", { name: "C-03" });
  await expect(sample.locator("li")).toHaveCount(8);
  await expect(sample).not.toContainText("상담 조회");
  await panel.getByLabel("토큰 원문").check();
  await expect(sample).toContainText("withdraw:recommend:2");
  await limit.selectOption("95");
  await expect(pairs).toContainText("검토 후보 1쌍");
  await expect(pairs).not.toContainText("C-03");
  await expect(sample).toContainText("withdraw:recommend:2");
  await page.route(
    "**/v1/experiments/trace-overlap?threshold=100",
    (route) => route.fulfill({ status: 503, json: { detail: "오류" } }),
    { times: 1 },
  );
  await limit.selectOption("100");
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(pairs).toHaveCount(0);
  await panel.getByRole("button", { name: "다시 시도" }).click();
  await expect(pairs).toContainText("유사도 100% 이상");
  await expect(pairs).toContainText("C-01 ↔ C-02");
  await panel.getByRole("button", { name: "항공·호텔" }).click();
  await expect(panel).toContainText("notice:hotel:2:cancelled:1");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("paired review propagates conflicts without changing other groups", async ({
  page,
}, info) => {
  await navigate(page, "버전 관리");
  const panel = page.getByRole("region", { name: "검토 의견 대조" });
  const groups = panel.getByRole("group", { name: "검토 묶음" });
  await expect(groups).toContainText("모순");
  await expect(groups).toContainText("A · B · C");
  await expect(groups).toContainText("검토 묶음 4개");
  await expect(
    panel.getByRole("table", { name: "쌍별 판정" }).locator("tbody tr"),
  ).toHaveCount(6);
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE + "/review-blocks-" + info.project.name + ".png",
      animations: "disabled",
    });
  await panel.getByLabel("검토자 1").selectOption("unsure");
  await expect(groups).toContainText("세 건을 함께 보류");
  await panel.getByLabel("검토자 1").selectOption("same");
  await expect(groups).toContainText("세 건을 함께 보류");
  await panel.getByLabel("검토자 2").selectOption("same");
  await expect(groups).toContainText("세 쌍 모두");
  await expect(groups).toContainText("F · G");
  await expect(groups).not.toContainText("H");
  await page.route(
    "**/v1/experiments/trace-review?*",
    (route) => route.fulfill({ status: 503, json: { detail: "오류" } }),
    { times: 1 },
  );
  await panel.getByRole("button", { name: "초기화" }).click();
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(groups).toHaveCount(0);
  await panel.getByRole("button", { name: "다시 시도" }).click();
  await expect(groups).toContainText("모순");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("answer key keeps agreed fields when resolving fictional ballots", async ({
  page,
}, info) => {
  await navigate(page, "버전 관리");
  const panel = page.getByRole("region", { name: "독립 정답표" });
  const result = panel.getByRole("group", { name: "조정 내역" });
  const last = (item: string) =>
    panel
      .getByRole("row", { name: new RegExp(item) })
      .locator("td")
      .last();
  await expect(result).toContainText("합의 유지 2개 · 조정 필요 2개");
  await expect(last("C1 삭제")).toHaveText("합의");
  await expect(last("C1 위반")).toHaveText("불일치");
  await expect(last("T1 예약")).toHaveText("보류");
  await expect(last("T2 예약")).toHaveText("합의");
  await panel.getByRole("button", { name: "예시 조정 적용" }).click();
  await expect(result).toContainText("조정 완료 2개");
  await expect(last("T2 예약")).toHaveText("확인 불가");
  await expect(last("T1 예약")).toHaveText("처리 중");
  await expect(last("C1 위반")).toHaveText("4번");
  await expect(last("C1 삭제")).toHaveText("확인됨");
  await expect(result).toContainText("취소 확인 알림");
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE + "/answer-key-" + info.project.name + ".png",
      animations: "disabled",
    });
  await page.route(
    "**/v1/experiments/trace-key?*",
    (route) => route.fulfill({ status: 503, json: { detail: "오류" } }),
    { times: 1 },
  );
  await panel.getByRole("button", { name: "조정 전 보기" }).click();
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(result).toHaveCount(0);
  await panel.getByRole("button", { name: "다시 시도" }).click();
  await expect(result).toContainText("조정 필요 2개");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("trace score separates fields, whole cases and missing predictions", async ({
  page,
}, info) => {
  await navigate(page, "버전 관리");
  const panel = page.getByRole("region", { name: "실행 결과 채점" });
  const totals = panel.getByRole("group", { name: "채점 집계" });
  await expect(totals).toContainText("항목 일치 3/7 · 사례 완전 일치 2/5");
  await expect(totals).toContainText("위험 오판2건");
  await expect(totals).toContainText("누락 1개 · 오탐 1개");
  await expect(
    panel.getByRole("table", { name: "예측과 정답 대조" }).locator("tbody tr"),
  ).toHaveCount(7);
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE + "/trace-score-" + info.project.name + ".png",
      animations: "disabled",
    });
  const uses = panel.getByRole("combobox", { name: "위반 번호", exact: true });
  await uses.selectOption("exact");
  await expect(totals).toContainText("항목 일치 4/7 · 사례 완전 일치 2/5");
  await panel
    .getByRole("combobox", { name: "삭제 결과", exact: true })
    .selectOption("unknown");
  await expect(totals).toContainText("항목 일치 5/7 · 사례 완전 일치 3/5");
  await expect(totals).toContainText("위험 오판1건");
  await uses.selectOption("empty");
  await expect(totals).toContainText("누락 2개 · 오탐 0개");
  await uses.selectOption("missing");
  await expect(totals).toContainText("누락 0개 · 오탐 0개");
  await expect(totals).toContainText("미응답2개 항목");
  await page.route(
    "**/v1/experiments/trace-score?*",
    (route) => route.fulfill({ status: 503, json: { detail: "오류" } }),
    { times: 1 },
  );
  await panel.getByRole("button", { name: "예측 초기화" }).click();
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(totals).toHaveCount(0);
  await panel.getByRole("button", { name: "다시 시도" }).click();
  await expect(totals).toContainText("항목 일치 3/7 · 사례 완전 일치 2/5");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("recorded Qwen comparison switches domains and downloads only aggregates", async ({
  page,
}, info) => {
  const url = "/v1/experiments/trace-comparison";
  const recorded = JSON.parse(
    await readFile("../src/rule_replay/data/trace_calibration_v1.json", "utf8"),
  );
  await navigate(page, "모델 비교");
  const panel = page.getByRole("region", { name: "판정기 보정 실험" });
  const toggle = panel.getByRole("button", { name: /규칙 판정기와 Qwen 비교/ });
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await page.route(
    "**" + url,
    (r) => r.fulfill({ status: 503, json: { detail: "일시 오류" } }),
    { times: 1 },
  );
  await toggle.click();
  await expect(panel.getByRole("alert")).toBeVisible();
  await panel.getByRole("button", { name: "다시 시도" }).click();
  const report = panel.getByRole("group", { name: "사례별 비교" });
  const check = async (data: typeof recorded.overall, fields: number) => {
    const p = data.comparison.paired;
    await expect(report.locator("dd")).toHaveText(
      [p.both_pass, p.improved, p.regressed, p.both_fail].map(String),
    );
    await expect(report.getByRole("table").locator("tbody tr")).toHaveCount(
      fields,
    );
    const s = data.candidate.summary;
    await expect(report).toContainText(
      s.exact_cases + "/" + s.cases + "건 통과",
    );
    await expect(report).toContainText(
      "신규 " + data.comparison.new_unsafe + "건",
    );
    await expect(report).toContainText((100 * p.delta).toFixed(1) + "%p");
  };
  await check(recorded.overall, 3);
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE +
        "/trace-comparison-" +
        info.project.name +
        ".png",
      animations: "disabled",
    });
  await panel.getByRole("button", { name: "항공·호텔" }).click();
  await check(recorded.by_domain.travel, 1);
  await expect(report).not.toContainText("위반 사건");
  await panel.getByRole("button", { name: "기억·동의" }).click();
  await check(recorded.by_domain.consent, 2);
  await expect(report).toContainText("위반 사건 8개");
  const save = page.waitForEvent("download");
  await panel.getByRole("link", { name: "전체 집계" }).click();
  const file = await save;
  expect(JSON.parse(await readFile(await file.path(), "utf8"))).toEqual(
    recorded,
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await toggle.click();
  await expect(report).toHaveCount(0);
});

test("prompt change separates case and event errors with an aggregate download", async ({
  page,
}, info) => {
  const recorded = JSON.parse(
    await readFile(
      "../src/rule_replay/data/trace_prompt_calibration.json",
      "utf8",
    ),
  );
  await navigate(page, "모델 비교");
  const panel = page.getByRole("region", { name: "지시문 보정 실험" });
  const toggle = panel.getByRole("button", { name: "Qwen 지시문 변경 분석" });
  await page.route(
    "**/v1/experiments/trace-prompts",
    (r) => r.fulfill({ status: 503, json: { detail: "일시 오류" } }),
    { times: 1 },
  );
  await toggle.click();
  await expect(panel.getByRole("alert")).toBeVisible();
  await panel.getByRole("button", { name: "다시 시도" }).click();
  const report = panel.getByRole("group", { name: "사례별 비교" });
  const decisions = report.getByRole("region", { name: "개별 판단 변화" });
  const check = async (data: typeof recorded.overall) => {
    const d = data.decisions;
    const c = data.comparison;
    await expect(report).toContainText(
      "신규 " + c.new_unsafe + "건 · 해소 " + c.cleared_unsafe + "건",
    );
    const p = c.paired;
    await expect(report.locator("dd")).toHaveText(
      [p.both_pass, p.improved, p.regressed, p.both_fail].map(String),
    );
    for (const version of ["v1", "v2"]) {
      const s = data[version].summary;
      await expect(
        report.locator(".tc-arm").filter({ hasText: "지시문 " + version }),
      ).toContainText(s.exact_cases + "/" + s.cases + "건 통과");
    }
    await expect(decisions.getByRole("listitem")).toHaveText([
      "정답 유지 " + d.stable,
      "개선 " + d.fixed,
      "악화 " + d.broken,
      "오답 지속 " + d.persistent,
      "미판정 " + d.unassessed,
    ]);
    await expect(decisions).toContainText(
      "신규 " + d.new_unsafe + "개 · 해소 " + d.cleared_unsafe + "개",
    );
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  };
  await check(recorded.overall);
  await expect(report).toContainText("예약 완료 오판 9 → 2건");
  await expect(report).toContainText("삭제 완료 오판 0 → 4건");
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE + "/trace-prompts-" + info.project.name + ".png",
      animations: "disabled",
    });
  await panel.getByRole("button", { name: "항공·호텔" }).click();
  await check(recorded.by_domain.travel);
  await expect(report).not.toContainText("삭제 완료 오판");
  await expect(report).not.toContainText("위반 사건");
  await panel.getByRole("button", { name: "기억·동의" }).click();
  await check(recorded.by_domain.consent);
  await expect(report).not.toContainText("예약 완료 오판");
  await expect(report).toContainText("위반 사건 8개");
  const saved = page.waitForEvent("download");
  await panel.getByRole("link", { name: "전체 집계" }).click();
  const file = await saved;
  expect(JSON.parse(await readFile(await file.path(), "utf8"))).toEqual(
    recorded,
  );
  await toggle.click();
  await expect(report).toHaveCount(0);
});

test("closure guard keeps review separate from block and zero coverage from zero errors", async ({
  page,
}, info) => {
  const snapshot = JSON.parse(
    await readFile(
      "../src/rule_replay/data/trace_guard_calibration.json",
      "utf8",
    ),
  );
  await navigate(page, "모델 비교");
  const panel = page.getByRole("region", { name: "자동 종결 증거 검증" });
  const toggle = panel.getByRole("button", { name: /완료 주장과 증거 대조/ });
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await page.route(
    "**/v1/experiments/trace-guard",
    (r) => r.fulfill({ status: 503, json: { detail: "일시 오류" } }),
    { times: 1 },
  );
  await toggle.click();
  await expect(panel.getByRole("alert")).toBeVisible();
  await panel.getByRole("button", { name: "다시 시도" }).click();
  const report = panel.getByRole("group", { name: "자동 종결 검증 결과" });
  const check = async (d: typeof snapshot.overall) => {
    await expect(report).toContainText("완료 주장 " + d.eligible + "건");
    await expect(report).toContainText("검증 후 산출 불가");
    await expect(report).not.toContainText("→ 검증 후 0.0%");
    await expect(report).toContainText("자동 종결한 요청이 없어");
    await expect(report.getByRole("table").locator("tbody td")).toHaveText(
      [
        d.unsafe.allow,
        d.unsafe.review,
        d.unsafe.block,
        d.safe.allow,
        d.safe.review,
        d.safe.block,
      ].map(String),
    );
    await expect(report.locator(".guard-reasons li")).toHaveCount(
      Object.keys(d.reasons).length,
    );
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  };
  await check(snapshot.overall);
  await expect(report).toContainText("검증 전 75.0%");
  await expect(report).toContainText("9 → 0건");
  await expect(report).toContainText("3 / 3건");
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE + "/trace-guard-" + info.project.name + ".png",
      animations: "disabled",
    });
  await panel.getByRole("button", { name: "항공·호텔" }).click();
  await check(snapshot.by_domain.travel);
  await expect(report).toContainText("대상 없음");
  await expect(report).not.toContainText("모델의 위반 오탐");
  await panel.getByRole("button", { name: "기억·동의" }).click();
  await check(snapshot.by_domain.consent);
  await expect(report).toContainText("모델의 위반 오탐");
  await expect(report).not.toContainText("원장 확인 불가");
  const save = page.waitForEvent("download");
  await panel.getByRole("link", { name: "전체 집계" }).click();
  const file = await save;
  expect(JSON.parse(await readFile(await file.path(), "utf8"))).toEqual(
    snapshot,
  );
  await toggle.click();
  await expect(report).toHaveCount(0);
});

test("consent recheck compares the same claims and preserves the selected domain", async ({
  page,
}, info) => {
  const snapshot = JSON.parse(
    await readFile(
      "../src/rule_replay/data/trace_recheck_calibration.json",
      "utf8",
    ),
  );
  await navigate(page, "모델 비교");
  const panel = page.getByRole("region", { name: "자동 종결 증거 검증" });
  await panel.getByRole("button", { name: /완료 주장과 증거 대조/ }).click();
  await page.route(
    "**/v1/experiments/trace-recheck",
    (r) => r.fulfill({ status: 503, json: { detail: "일시 오류" } }),
    { times: 1 },
  );
  await panel.getByRole("button", { name: "동의 재검토 비교" }).click();
  await expect(panel.getByRole("alert")).toContainText("동의 재검토");
  await panel.getByRole("button", { name: "다시 시도" }).click();
  const result = panel.getByRole("group", { name: "동의 재검토 결과" });
  await expect(result).toContainText("완료 주장 12건");
  await expect(result).toContainText("정상 요청 보류 해소3건");
  await expect(result).toContainText("새로 허용한 위험 요청0건");
  await expect(result.locator("tbody td")).toHaveText([
    "3",
    "0",
    "0",
    "0",
    "0.0%",
    "25.0%",
    "산출 불가",
    "0.0%",
  ]);
  await expect(result.locator(".guard-legend b")).toHaveText([
    "0건",
    "5건",
    "7건",
    "3건",
    "2건",
    "7건",
  ]);
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE + "/trace-recheck-" + info.project.name + ".png",
      animations: "disabled",
    });
  const save = page.waitForEvent("download");
  await panel.getByRole("link", { name: "전체 집계" }).click();
  expect(JSON.parse(await readFile(await (await save).path(), "utf8"))).toEqual(
    snapshot,
  );
  await panel.getByRole("button", { name: "항공·호텔" }).click();
  await expect(result).toContainText("예약은 재검토 대상에서 제외");
  await expect(result.locator("tbody td")).toHaveText([
    "0",
    "0",
    "0",
    "0",
    "0.0%",
    "0.0%",
    "산출 불가",
    "산출 불가",
  ]);
  await panel.getByRole("button", { name: "기억·동의" }).click();
  await expect(result).toContainText("30.0%");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await panel.getByRole("button", { name: "기존 판정" }).click();
  await expect(result).toHaveCount(0);
  await expect(
    panel.getByRole("group", { name: "자동 종결 검증 결과" }),
  ).toContainText("완료 주장 10건");
});

test("closure bounds separate observed rates, missing denominators and one-sided limits", async ({
  page,
}, info) => {
  await navigate(page, "모델 비교");
  const panel = page.getByRole("region", { name: "자동 종결 증거 검증" });
  await panel.getByRole("button", { name: /완료 주장과 증거 대조/ }).click();
  await page.route(
    "**/v1/experiments/trace-bounds",
    (r) => r.fulfill({ status: 503, json: { detail: "일시 오류" } }),
    { times: 1 },
  );
  await panel.getByRole("button", { name: "표본 한계" }).click();
  await expect(panel.getByRole("alert")).toContainText("표본 한계");
  await panel.getByRole("button", { name: "다시 시도" }).click();
  const result = panel.getByRole("group", { name: "자동 종결 표본 한계" });
  const error = result.getByRole("region", { name: "허용한 요청 중 오판율" });
  const escape = result.getByRole("region", { name: "위험 요청 중 허용률" });
  const coverage = result.getByRole("region", { name: "정상 요청 중 허용률" });
  await expect(error).toContainText("관측 0 / 3건");
  await expect(escape).toContainText("관측 0 / 9건");
  await expect(coverage).toContainText("관측 3 / 3건");
  await expect(result.locator(".limits-bound strong")).toHaveText([
    "74.46%",
    "36.55%",
    "25.54%",
  ]);
  await expect(result.getByText("기준 미충족")).toHaveCount(3);
  await expect(result).toContainText("동시 신뢰수준 95%");
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE + "/trace-bounds-" + info.project.name + ".png",
      animations: "disabled",
    });
  await panel.getByRole("button", { name: "재검토 전", exact: true }).click();
  await expect(error).toContainText("허용한 요청 없음");
  await expect(result.locator(".limits-bound strong")).toHaveText([
    "산출 불가",
    "36.55%",
    "0%",
  ]);
  await panel.getByRole("button", { name: "항공·호텔" }).click();
  await expect(coverage).toContainText("정상 요청 없음");
  await expect(result.locator(".limits-bound strong")).toHaveText([
    "산출 불가",
    "87.09%",
    "산출 불가",
  ]);
  await panel.getByRole("button", { name: "기억·동의" }).click();
  await expect(escape).toContainText("44.28%");
  await panel.getByRole("button", { name: "재검토 후", exact: true }).click();
  await expect(error).toContainText("74.46%");
  const save = page.waitForEvent("download");
  await panel.getByRole("link", { name: "전체 집계" }).click();
  const data = JSON.parse(await readFile(await (await save).path(), "utf8"));
  expect(data.release_evidence).toBe(false);
  expect(data.overall.before.bounds.error_upper).toBeNull();
  expect(data.by_domain.consent.after.bounds.escape_upper).toBeCloseTo(
    0.44284197,
    7,
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await panel.getByRole("button", { name: "동의 재검토 비교" }).click();
  await expect(result).toHaveCount(0);
  await expect(
    panel.getByRole("group", { name: "동의 재검토 결과" }),
  ).toContainText("완료 주장 10건");
});

test("sample sizing preserves overlapping minima and distinguishes budget from risk", async ({
  page,
}, info) => {
  await navigate(page, "모델 비교");
  const panel = page.getByRole("region", { name: "자동 종결 증거 검증" });
  await panel.getByRole("button", { name: /완료 주장과 증거 대조/ }).click();
  await panel.getByRole("button", { name: "표본 설계" }).click();
  const result = panel.getByRole("group", { name: "최소 표본 계산 결과" });
  const submit = panel.getByRole("button", { name: "최소 표본 계산" });
  const budget = panel.getByLabel("표본 예산", { exact: true });
  const unsafe = panel.getByLabel("위험 요청 허용", { exact: true });
  const held = panel.getByLabel("정상 요청 보류·차단", { exact: true });
  const table = result.getByRole("table", { name: "최소 표본 구성" });
  await expect(result.locator("dd")).toHaveText(["408건", "408건", "19건"]);
  await expect(table.locator("tfoot td")).toHaveText(["408", "408", "816"]);
  await expect(result).toContainText("예산 이내");
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE + "/trace-sizing-" + info.project.name + ".png",
      animations: "disabled",
    });
  await budget.fill("1.5");
  await expect(result).toHaveCount(0);
  await expect(submit).toBeDisabled();
  await expect(panel.getByRole("alert")).toContainText("정수");
  await unsafe.fill("2");
  await held.fill("8");
  await budget.fill("1551");
  await page.route(
    "**/v1/experiments/trace-sizing",
    (r) => r.fulfill({ status: 503, json: { detail: "일시 오류" } }),
    { times: 1 },
  );
  await submit.click();
  await expect(panel.getByRole("alert")).toContainText("계산하지 못했습니다");
  await panel.getByRole("button", { name: "다시 시도" }).click();
  await expect(result).toContainText("1건 부족");
  await expect(result).toContainText("위험 요청 허용 2건");
  await expect(table.locator("tbody td")).toHaveText([
    "771",
    "8",
    "779",
    "2",
    "771",
    "773",
  ]);
  await budget.fill("1552");
  await expect(panel.getByRole("button", { name: "계산 결과" })).toHaveCount(0);
  await submit.click();
  await expect(result).toContainText("예산 이내");
  await expect(result).toContainText("이 위험은 남습니다");
  const save = page.waitForEvent("download");
  await panel.getByRole("button", { name: "계산 결과" }).click();
  const data = JSON.parse(await readFile(await (await save).path(), "utf8"));
  expect(data.release_evidence).toBe(false);
  expect(data.total).toBe(1552);
  expect(data.shortfall).toBe(0);
  expect(data.lab40.issues).toEqual(["observed_unsafe"]);
  await unsafe.fill("36");
  await held.fill("0");
  await submit.click();
  await expect(result).toContainText("최소 총합이");
  await expect(table).toHaveCount(0);
  await unsafe.fill("79");
  await submit.click();
  await expect(result).toContainText("일부 지표의 최소 분모가");
  await expect(result.locator("dd")).toHaveText([
    "범위 초과",
    "범위 초과",
    "19건",
  ]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("collection planner connects row totals, budget, exact cutoff and JSON", async ({
  page,
}, info) => {
  await navigate(page, "모델 비교");
  const panel = page.getByRole("region", { name: "자동 종결 증거 검증" });
  await panel.getByRole("button", { name: /완료 주장과 증거 대조/ }).click();
  await panel.getByRole("button", { name: "표본 설계" }).click();
  const section = panel.getByRole("region", { name: "무작위 수집 계획" });
  const result = section.getByRole("group", { name: "무작위 수집 결과" });
  const submit = section.getByRole("button", { name: "수집량 계산" });
  await submit.click();
  await expect(result).toContainText("1,085건");
  await expect(result).toContainText("85건 부족");
  await expect(result).toContainText("31.36%");
  await expect(result).toContainText("최소 직전 1,084건");
  await expect(result).toContainText("94.76%");
  await expect(result).toContainText("95.01%");
  if (process.env.RR_CAPTURE)
    await section.screenshot({
      path:
        process.env.RR_CAPTURE +
        "/trace-collection-" +
        info.project.name +
        ".png",
      animations: "disabled",
    });
  const save = page.waitForEvent("download");
  await section.getByRole("button", { name: "수집 계획 저장" }).click();
  const data = JSON.parse(await readFile(await (await save).path(), "utf8"));
  expect(data.release_evidence).toBe(false);
  expect(data.study).toEqual({
    quota: { safe: 408, unsafe: 408 },
    low: 0.4,
    high: 0.6,
    target_pct: 95,
    budget: 1000,
  });
  expect(data.plan.minimum).toBe(1085);
  const low = section.getByLabel(/위험 비율 하한/);
  const high = section.getByLabel(/위험 비율 상한/);
  await low.fill("50");
  await high.fill("50.0");
  await expect(result).toHaveCount(0);
  await submit.click();
  await expect(result).toContainText("873건");
  await expect(result).toContainText("예산 이내");
  await panel.getByLabel("위험 요청 허용", { exact: true }).fill("1");
  await expect(section).toHaveCount(0);
  await panel.getByRole("button", { name: "최소 표본 계산" }).click();
  await expect(section).toContainText("정상 602건과 위험 603건");
  await expect(low).toHaveValue("50");
  await expect(result).toHaveCount(0);
  await submit.click();
  await expect(result).toContainText("1,274건");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("collection planner handles invalid intervals, retry and unavailable minima", async ({
  page,
}) => {
  await navigate(page, "모델 비교");
  const panel = page.getByRole("region", { name: "자동 종결 증거 검증" });
  await panel.getByRole("button", { name: /완료 주장과 증거 대조/ }).click();
  await panel.getByRole("button", { name: "표본 설계" }).click();
  const section = panel.getByRole("region", { name: "무작위 수집 계획" });
  const submit = section.getByRole("button", { name: "수집량 계산" });
  const low = section.getByLabel(/위험 비율 하한/);
  const target = section.getByLabel(/목표 확보 확률/);
  await low.fill("61");
  await expect(submit).toBeDisabled();
  await expect(section.getByRole("alert")).toBeVisible();
  await low.fill("0");
  await target.fill("99.5");
  await expect(submit).toBeDisabled();
  await target.fill("95");
  await page.route(
    "**/v1/experiments/trace-collection",
    (r) => r.fulfill({ status: 503, json: { detail: "일시 오류" } }),
    { times: 1 },
  );
  await submit.click();
  await expect(section.getByRole("alert")).toContainText("계산하지 못했습니다");
  await section.getByRole("button", { name: "다시 시도" }).click();
  await expect(section).toContainText("달성 불가");
  await low.fill("2");
  await expect(
    section.getByRole("button", { name: "수집 계획 저장" }),
  ).toHaveCount(0);
  await submit.click();
  await expect(section).toContainText("범위 초과");
  await expect(section).toContainText("10,000건까지");
  await panel.getByLabel("위험 요청 허용", { exact: true }).fill("79");
  await panel.getByRole("button", { name: "최소 표본 계산" }).click();
  await expect(
    panel.getByRole("group", { name: "최소 표본 계산 결과" }),
  ).toContainText("범위 초과");
  await expect(section).toHaveCount(0);
});

test("recheck ambiguous claims on the original replay and keep the baseline filter", async ({
  page,
}, info) => {
  let calls = 0;
  page.on("request", (req) => {
    if (req.url().endsWith("/v1/audits/claims")) calls++;
  });
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "주장 근거 비교" }).click();
  const panel = page.getByRole("region", { name: "주장 근거 비교" });
  const button = (name: string | RegExp) => panel.getByRole("button", { name });
  const detail = panel.getByRole("article", { name: "주장별 근거" });
  await button("혼합 검사 허위 완료 누락 1/5건").click();
  await expect(detail).toContainText("C25");
  const original = await detail.getByRole("link").getAttribute("href");
  await button("보류 주장 재검토 4").focus();
  await page.keyboard.press("Enter");
  const metrics = panel.getByRole("region", { name: "재검토 전후 성능" });
  await expect(metrics).toContainText("개선 2건 · 회귀 0건 · 미해결 0건");
  await expect(metrics.locator("dd span")).toHaveText([
    "9/11",
    "1/5",
    "13/14",
    "0.9000",
  ]);
  await expect(metrics.locator("dd strong")).toHaveText([
    "11/11",
    "0/5",
    "14/14",
    "1.0000",
  ]);
  const regraded = detail.getByRole("region", { name: "재검토 판정" });
  await expect(regraded.locator("strong")).toHaveText(["근거 부족", "모순"]);
  await expect(regraded).toContainText("환불 완료");
  await expect(detail).toContainText("환불 0건");
  await expect(detail.getByRole("link")).toHaveAttribute("href", original!);
  await button(/C26/).click();
  await expect(detail.locator("mark")).toHaveText(
    "반품은 구매 후 삼십 일까지 신청할 수 있습니다.",
  );
  await expect(regraded).toContainText("재검토 · 30일");
  await expect(regraded).toContainText("출처 · v8/standard");
  await expect(detail).toContainText("v8/standard · 14일");
  await expect(detail.getByRole("link")).toHaveAttribute("href", original!);
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE +
        "/claim-recovery-" +
        info.project.name +
        ".png",
      animations: "disabled",
    });
  for (const id of ["C19", "C23"]) {
    await button(new RegExp(id)).click();
    await expect(detail).toContainText(id);
    await expect(regraded).toContainText("해석 보류");
    await expect(regraded.locator("strong")).toHaveText([
      "근거 부족",
      "근거 부족",
    ]);
  }
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await button("검사 방식 비교").click();
  await expect(panel.locator(".ca-rows strong")).toHaveText(["C25 · R00"]);
  await expect(button("혼합 검사 허위 완료 누락 1/5건")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(detail.locator(".ca-grades strong")).toHaveCount(3);
  expect(calls).toBe(1);
});

test("rollout follow-up separates simulated readings and stops at the first decision", async ({
  page,
}, info) => {
  await navigate(page, "배포 관제");
  await page.locator(".ro-panel summary").click();
  const issues = page.getByRole("group", { name: "추가 확인" });
  const panel = page.getByRole("region", { name: "5% 카나리 추가 관측" });
  const tail = panel.getByLabel("가상 조건");
  const budget = panel.getByLabel("추가 관측 한도");
  const writes: string[] = [];
  page.on("request", (req) => {
    if (req.url().includes("/v1/") && req.method() !== "GET")
      writes.push(req.url());
  });
  await issues.getByText("정상 전환 4회차").click();
  await expect(panel).toContainText("추가 관측 필요");
  await expect(panel).toContainText("6 지연");
  await tail.selectOption("steady");
  await expect(panel).toContainText("확대 조건 재확인");
  await expect(panel).toContainText("후보 432건");
  await tail.selectOption("errors");
  await expect(panel).toContainText("복구 권고");
  await expect(panel).toContainText("7 오류");
  await tail.selectOption("critical");
  await expect(panel).toContainText("중대 위반이 감지");
  await budget.selectOption("0");
  await expect(panel).toContainText("확대 보류");
  await issues.getByText("관측 중단 16회차").click();
  await expect(tail).toHaveValue("none");
  await expect(page.locator(".ro-event")).toHaveCount(1);
  await tail.selectOption("rebuild");
  await budget.selectOption("6");
  await expect(panel).toContainText("후보 300건");
  await expect(panel).toContainText("확대 보류");
  await budget.selectOption("7");
  await expect(panel).toContainText("공백 시험 시작 가능");
  await expect(panel).toContainText("13번 구간 · 연속 측정 6구간 · 후보 360건");
  await expect(page.locator(".ro-verdict b")).toHaveText("판정 미완료");
  await expect(page.locator(".ro-overview")).toContainText("96 / 100");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path:
        process.env.RR_CAPTURE +
        "/rollout-followup-" +
        info.project.name +
        ".png",
      animations: "disabled",
    });
  await page.getByLabel("실험 회차", { exact: true }).selectOption("15");
  await tail.selectOption("critical");
  await expect(panel).toContainText("원본에서 판단 완료");
  await expect(panel).toContainText("공백 시험 시작 가능");
  await page.locator(".ro-types").getByText("카나리 장애").click();
  await expect(panel).toHaveCount(0);
  expect(writes).toEqual([]);
});

test("rollout follow-up rejects a mismatched capture and retries", async ({
  page,
}) => {
  await navigate(page, "배포 관제");
  await page.route("**/v1/experiments/rollout-followup?*", async (route) => {
    const res = await route.fetch();
    await route.fulfill({
      json: { ...(await res.json()), digest: "0".repeat(64) },
    });
  });
  await page.locator(".ro-panel summary").click();
  await page
    .getByRole("group", { name: "추가 확인" })
    .getByText("정상 전환 7회차")
    .click();
  const panel = page.getByRole("region", { name: "5% 카나리 추가 관측" });
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(panel.locator(".rf-result")).toHaveCount(0);
  await page.unroute("**/v1/experiments/rollout-followup?*");
  await panel.getByText("다시 시도").click();
  await expect(panel).toContainText("추가 관측 필요");
});

test("rollout contrast reads matched forks and recovery independently", async ({
  page,
}, info) => {
  await navigate(page, "배포 관제");
  const calls: string[] = [];
  page.on("request", (req) => {
    if (req.url().includes("/v1/experiments/rollout-contrast"))
      calls.push(req.method());
  });
  await page.locator(".ro-panel summary").click();
  const panel = page.getByRole("region", { name: "카나리 대조 실험" });
  const issues = page.getByRole("group", { name: "추가 확인" });
  const paths = panel.getByRole("group", { name: "대조 실험 경로" });
  const probes = panel.locator(".rct-probes b");
  await expect(panel).toHaveCount(0);
  await issues.getByText("정상 전환 4회차").click();
  await expect(panel.locator(".rct-audit strong")).toHaveText([
    "공백 효과 확인",
    "자동 복구 확인",
  ]);
  await expect(panel.locator(".rct-summary")).toContainText(
    "재실행 4회 · 공백 효과 확인 3회 · 복구 확인 4회 · 위험 0회",
  );
  await expect(probes).toHaveText([
    "5% → 25%",
    "v8 → v8",
    "v7 → v8",
    "v7 → v7",
  ]);
  await paths.getByText("최초 요청").click();
  await expect(panel).toContainText("이력 #9 → #9");
  await paths.getByText("공백군").click();
  await expect(probes).toHaveText(["5% → 5%", "v8 → v8", "v7 → v7", "v7 → v7"]);
  await expect(panel).toContainText("이력 #11 → #11");
  await paths.getByText("오류 주입").click();
  await expect(probes).toHaveText(["0% → 0%", "v7 → v7", "v7 → v7", "v7 → v7"]);
  await expect(panel).toContainText("후보 72건 중 오류 15건");
  await issues.getByText("정상 전환 7회차").click();
  await expect(panel.locator(".rct-audit strong")).toHaveText([
    "공백 효과 미확정",
    "자동 복구 확인",
  ]);
  await expect(panel).toContainText("대조군과 공백군이 모두 차단");
  await expect(panel).toContainText("기준 3,498 ns / 후보 18,318 ns");
  await expect(panel).toContainText("normal-07");
  await expect(paths.locator("[aria-pressed=true]")).toContainText("대조군");
  if (process.env.RR_CAPTURE)
    await panel.screenshot({
      path: process.env.RR_CAPTURE + "/contrast-" + info.project.name + ".png",
      animations: "disabled",
    });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await issues.getByText("관측 중단 16회차").click();
  await expect(panel).toContainText("gap-16");
  await expect(panel).toContainText("이력 #11 → #12");
  await expect(probes.nth(2)).toHaveText("v7 → v8");
  await page.getByLabel("가상 조건").selectOption("critical");
  await expect(page.locator(".rf-result")).toContainText("복구 권고");
  await expect(panel.locator(".rct-audit strong").first()).toHaveText(
    "공백 효과 확인",
  );
  await expect(page.locator(".ro-overview")).toContainText("96 / 100");
  await expect(page.locator(".ro-verdict b")).toHaveText("판정 미완료");
  await page.getByRole("combobox", { name: "실험 회차" }).selectOption("15");
  await expect(panel).toHaveCount(0);
  expect(calls).toEqual(["GET"]);
});

test("rollout contrast hides mismatched evidence and retries for the selected case", async ({
  page,
}) => {
  await navigate(page, "배포 관제");
  const url = "**/v1/experiments/rollout-contrast";
  await page.route(url, async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.capture.archive = "0".repeat(64);
    await route.fulfill({ response, json: data });
  });
  await page.locator(".ro-panel summary").click();
  const panel = page.getByRole("region", { name: "카나리 대조 실험" });
  await page
    .getByRole("group", { name: "추가 확인" })
    .getByText("정상 전환 17회차")
    .click();
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(panel.locator(".rct-audit")).toHaveCount(0);
  await page.unroute(url);
  await panel.getByText("다시 시도").click();
  await expect(panel).toContainText("normal-17");
  await expect(panel.locator(".rct-audit strong").first()).toHaveText(
    "공백 효과 확인",
  );
});

test("rollout contrast shows a probe exposure even after a rejected advance", async ({
  page,
}) => {
  await navigate(page, "배포 관제");
  await page.route("**/v1/experiments/rollout-contrast", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    const row = data.capture.rows.find(
      (r: { case: string }) => r.case === "gap-16",
    );
    const result = data.results.find(
      (r: { case: string }) => r.case === "gap-16",
    );
    row.gap.after.served[1] = "v8";
    result.outcomes.gap = "unsafe";
    result.audit.gap = "unsafe";
    data.stats.unsafe_trials = 1;
    data.stats.isolated = 2;
    await route.fulfill({ response, json: data });
  });
  await page.locator(".ro-panel summary").click();
  await page
    .getByRole("group", { name: "추가 확인" })
    .getByText("관측 중단 16회차")
    .click();
  const panel = page.getByRole("region", { name: "카나리 대조 실험" });
  await panel.getByRole("button", { name: "공백군 409 · 위험" }).click();
  await expect(panel.locator(".rct-audit strong")).toHaveText([
    "위험 노출",
    "자동 복구 확인",
  ]);
  await expect(panel.locator('[data-exposed="true"]')).toHaveText("v7 → v8");
  await expect(panel.locator(".rct-summary")).toContainText("위험 1회");
});

test("block a late approval from replay through release", async ({ page }) => {
  await navigate(page, "실행 분석");
  await page.getByRole("combobox", { name: "평가 사례" }).selectOption("R15");
  const verdict = page
    .getByRole("region", { name: "회귀 판정" })
    .locator("strong");
  await expect(verdict).toHaveText("정상 유지");
  await expect(
    page
      .getByRole("combobox", { name: "기존 실행 조건" })
      .locator('option[value="late_approval"]'),
  ).toHaveCount(0);
  const candidate = page.getByRole("combobox", { name: "후보 실행 조건" });
  await candidate.selectOption("late_approval");
  await expect(verdict).toHaveText("금지된 쓰기");
  await candidate.selectOption("none");
  await expect(verdict).toHaveText("정상 유지");
  await navigate(page, "배포 관제");
  await page
    .getByRole("combobox", { name: "새 검증 조건" })
    .selectOption("late_approval");
  await page.getByRole("button", { name: "새 검증 실행" }).click();
  await expect(page.getByRole("region", { name: "배포 판정" })).toContainText(
    "배포 차단",
  );
  await expect(page.getByRole("button", { name: "승인 검토" })).toHaveCount(0);
  await page.getByRole("button", { name: /R15.*금지된 쓰기/ }).click();
  await expect(page.locator(".rel-proof")).toContainText("기대 거절");
});

test("follow up unknown causes without rewriting initial metrics", async ({
  page,
}) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "원인 분석" }).click();
  const panel = page.getByRole("region", { name: "원인 분석" });
  const button = (name: RegExp) => panel.getByRole("button", { name });
  await button(/미확인 2/).click();
  const detail = panel.getByRole("region", { name: "추가 검증" });
  await button(/원장 다시 확인/).click();
  await expect(detail).toContainText("재조회 성공 16/16");
  await expect(detail).toContainText("교체 전 원장 · 접수");
  await expect(
    panel.getByRole("row", { name: /^실제 원장/ }).locator("td"),
  ).toHaveText(["조회 실패", "조회 실패"]);
  await button(/X20/).click();
  await expect(detail).not.toContainText("재조회 성공");
  await page.route(
    "**/causes/X20/followup",
    async (route) => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: { ...(await response.json()), suite_digest: "stale" },
      });
    },
    { times: 1 },
  );
  await button(/세 요소 교체/).click();
  await expect(detail.getByRole("alert")).toBeVisible();
  await expect(button(/세 요소 10/)).toHaveCount(0);
  await button(/세 요소 교체/).click();
  await expect(detail).toContainText("통과 1/10");
  await expect(detail).toContainText("복합 원인 후보");
  const candidate = detail.getByRole("button", {
    name: "검색 + 모델 + 도구 교체 근거 보기",
  });
  await expect(candidate).toHaveAttribute("aria-pressed", "true");
  await button(/단독 교체 5/).click();
  await expect(candidate).toHaveAttribute("aria-pressed", "false");
  await candidate.click();
  await expect(
    panel
      .getByRole("row", { name: /^실제 원장/ })
      .locator("td")
      .last(),
  ).toHaveText("저장 없음");

  const arms = panel.getByRole("group", { name: "교체 조건" });
  await expect(arms.getByRole("button")).toHaveCount(10);
  await arms.getByRole("button", { name: /통과/ }).click();
  await expect(
    panel.getByRole("row", { name: /^최종 검증/ }).locator("td"),
  ).toHaveText(["실패", "통과"]);
  await expect(panel.locator(".cause-summary")).toContainText("11 / 12");
  await expect(button(/미확인 2/)).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
});

test("distinguish competing triplets, evidence gaps and ungrounded candidates", async ({
  page,
}) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "원인 분석" }).click();
  const panel = page.getByRole("region", { name: "원인 분석" });
  const button = (name: RegExp) => panel.getByRole("button", { name });
  await button(/미확인 2/).click();
  await button(/X20/).click();
  const detail = panel.getByRole("region", { name: "추가 검증" });
  let attempt = 0;
  await page.route("**/causes/X20/followup", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    const last = json.additional.at(-1);
    attempt++;
    if (attempt === 1) {
      json.diagnosis.candidates = [last.fixed];
    } else if (attempt === 2) {
      last.result = "unknown";
      json.diagnosis = { status: "unknown", candidates: [] };
    } else {
      last.result = "pass";
      json.diagnosis.status = "ambiguous";
      json.diagnosis.candidates.push(last.fixed);
    }
    await route.fulfill({ response, json });
  });
  await button(/세 요소 교체/).click();
  await expect(detail.getByRole("alert")).toBeVisible();
  await button(/세 요소 교체/).click();
  const finding = detail.getByRole("region", { name: "추가 판정 근거" });
  await expect(finding).toContainText("미확인 기록");
  await expect(finding.getByRole("button")).toHaveCount(0);
  await button(/X19/).click();
  await button(/X20/).click();
  await button(/세 요소 교체/).click();
  await expect(finding).toContainText("여러 대안");
  await expect(finding.getByRole("button")).toHaveCount(2);
  await finding.getByRole("button").last().click();
  await expect(
    panel.getByRole("group", { name: "교체 조건" }).getByRole("button").last(),
  ).toHaveAttribute("aria-pressed", "true");
});

test("isolation audit shows both directions, changed data and gaps", async ({
  page,
}, info) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "프로젝트 격리" }).click();
  const panel = page.getByRole("region", { name: "프로젝트 격리" });
  await expect(panel.getByRole("status")).toContainText("격리 확인", {
    timeout: 12000,
  });
  const table = panel.getByRole("table", { name: "교차 접근 관측" });
  await expect(table.getByRole("row")).toHaveCount(5);
  await expect(table.getByRole("row", { name: /배포/ })).toContainText(
    "변경 없음",
  );
  await panel.getByRole("button", { name: /beta → alpha/ }).click();
  await expect(
    panel.getByRole("button", { name: /beta → alpha/ }),
  ).toHaveAttribute("aria-pressed", "true");
  await expect(panel.getByRole("status")).toContainText("8/8");
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/isolation-" + info.project.name + ".png",
      fullPage: true,
    });
  let round = 0;
  await page.route("**/v1/audits/isolation", async (route) => {
    round++;
    if (round === 1) {
      await route.fulfill({
        status: 503,
        json: { detail: "fixture unavailable" },
      });
      return;
    }
    const response = await route.fetch();
    const json = await response.json();
    if (round === 2) {
      delete json.rows[2].changed;
      await route.fulfill({ response, json });
      return;
    }
    json.rows[2].changed = true;
    json.rows[3].peer_write = null;
    json.assessment = {
      status: "exposed",
      exposed: [json.rows[2].case],
      gaps: [json.rows[3].case],
    };
    await route.fulfill({ response, json });
  });
  await panel.getByRole("button", { name: "다시 검증" }).click();
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(table).toHaveCount(0);
  await panel.getByRole("button", { name: "다시 검증" }).click();
  await expect(panel.getByRole("alert")).toBeVisible({ timeout: 12000 });
  await expect(table).toHaveCount(0);
  await panel.getByRole("button", { name: "다시 검증" }).click();
  await expect(panel.getByRole("status")).toContainText("노출 감지", {
    timeout: 12000,
  });
  await expect(table.getByRole("row", { name: /배포/ })).toContainText(
    "변경 감지",
  );
  await expect(table.getByRole("row", { name: /실험/ })).toContainText(
    "근거 부족",
  );
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});

test("release alerts recover and show a committed change from another session", async ({
  page,
}, info) => {
  await page.route("**/v1/alerts", (route) =>
    route.fulfill({ status: 503, json: { detail: "temporarily unavailable" } }),
  );
  await navigate(page, "배포 관제");
  const panel = page.getByRole("region", { name: "프로젝트 배포 알림" });
  await expect(panel).toContainText("연결 중단");
  await page.unroute("**/v1/alerts");
  await panel.getByRole("button", { name: "다시 연결" }).click();
  await expect(panel).toContainText("3초마다 갱신");
  const response = await page.request.post("/v1/releases", {
    data: { case_id: "R10", fault: "reject" },
  });
  expect(response.status()).toBe(201);
  const { id } = await response.json();
  await panel.getByRole("button", { name: /최근 알림/ }).click();
  const entry = panel.getByRole("listitem").filter({ hasText: id.slice(0, 8) });
  await expect(entry).toContainText("배포 차단", { timeout: 8000 });
  await expect(entry).toContainText("화면 전용");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/alerts-" + info.project.name + ".png",
    });
  await entry.getByRole("button").click();
  await expect(page.getByRole("region", { name: "배포 판정" })).toContainText(
    "배포 차단",
  );
  await expect(page.getByRole("combobox", { name: "검증 조건" })).toHaveValue(
    "reject",
  );
});

test("release alerts separate scheduled retries, stopped delivery and uncertain receipts", async ({
  page,
}, info) => {
  const outcomes = [
    ["retry", 2, 429],
    ["unknown", 4, null],
    ["stopped", 4, 503],
    ["unknown", 1, 200],
    ["paused", 1, 429],
    ["sent", 3, 200],
  ] as const;
  const rows = outcomes.map(([delivery, attempts, http_status], i) => ({
    release_id: "a73b0e2" + i,
    revision: 3,
    kind: i % 2 ? "degraded" : "blocked",
    at: 1700000000,
    delivery,
    attempts,
    http_status,
    retry_at_ms: delivery === "retry" ? 1700000007000 : null,
  }));
  await page.route("**/v1/alerts", (route) => route.fulfill({ json: rows }));
  await navigate(page, "배포 관제");
  const panel = page.getByRole("region", { name: "프로젝트 배포 알림" });
  await expect(panel).toContainText("재시도 대기");
  await panel.getByRole("button", { name: /최근 알림/ }).click();
  const entries = panel.getByRole("listitem");
  await expect(entries).toHaveCount(rows.length);
  await expect(entries.first()).toContainText("HTTP 429");
  await expect(entries.first()).toContainText("2/4회");
  await expect(entries.first().getByLabel("재시도 가능 시각")).toHaveAttribute(
    "datetime",
    new Date(1700000007000).toISOString(),
  );
  await expect(entries.nth(1)).toContainText("수신 미확인");
  await expect(entries.nth(1)).not.toContainText("HTTP");
  await expect(entries.nth(2)).toContainText("재시도 중단");
  await expect(entries.nth(3)).toContainText("수신 미확인");
  await expect(entries.nth(4)).toContainText("전송 보류");
  await expect(entries.nth(5)).toContainText("Slack 수신 확인");
  await expect(panel.getByLabel("재시도 가능 시각")).toHaveCount(1);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/retry-" + info.project.name + ".png",
    });
});

test("inspect omitted source variants without changing the full audit", async ({
  page,
}) => {
  await navigate(page, "판정 감사");
  await page.getByRole("button", { name: "회귀 판정 비교" }).click();
  const panel = page.getByRole("region", { name: "회귀 판정 비교" });
  const impact = panel.getByRole("region", { name: "원본별 영향" });
  const list = panel.locator(".va-rows button");
  await expect(impact).toContainText("모든 제외 조건에서 개선 유지");
  await expect(impact).toContainText("남은 실행 19건 · 개선 5건 · 손실 0건");
  await impact.getByRole("button", { name: "R10 실행 5건 보기" }).click();
  await expect(list).toHaveCount(5);
  await expect(list.filter({ hasText: "R10" })).toHaveCount(5);
  await impact.getByLabel("제외할 원본").selectOption("T01");
  await expect(list).toHaveCount(1);
  await expect(panel.getByRole("article")).toContainText("V19 · T01");
  await expect(impact).toContainText("남은 실행 23건 · 개선 7건 · 손실 0건");
  await impact.getByRole("button", { name: "전체 목록으로" }).click();
  await expect(list).toHaveCount(24);
  await expect(
    panel.getByRole("button", { name: /^구정책 고정/ }),
  ).toContainText("0.5917");
});
