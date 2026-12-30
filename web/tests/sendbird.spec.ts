import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

const html = readFileSync("../src/rule_replay/sendbird/console.html", "utf8");

test("채팅 저장과 접수 누락을 구분하고 이후 전송이 불확실하면 멈춘다", async ({
  page,
}) => {
  const origin = "http://127.0.0.1:8766";
  let sent = 0;
  const state = {
    mode: "sendbird",
    revision: 0,
    limit: 6,
    stopped: false,
    turn: null,
  };
  await page.route("**/*", async (route) => {
    const r = route.request();
    if (r.url() === origin + "/")
      return route.fulfill({ contentType: "text/html", body: html });
    expect(r.headers()["x-rr-session"]).toBe("mock");
    if (r.url() === origin + "/state") return route.fulfill({ json: state });
    expect(r.url()).toBe(origin + "/turn");
    expect(r.postDataJSON()).toEqual({ fault: "missing", revision: sent });
    sent++;
    if (sent === 1)
      return route.fulfill({
        json: {
          ...state,
          revision: 1,
          turn: {
            question: "반품 요청",
            answer: "접수됐습니다.",
            fault: "missing",
            tickets: 0,
            refunds: 0,
            completion: "contradicted",
            resolution: "unresolved",
            gate: "block",
            verdict: "regression",
            message_ids: ["1234567890123456789", "1234567890123456790"],
          },
        },
      });
    return route.fulfill({
      status: 502,
      json: {
        ...state,
        revision: 2,
        stopped: true,
        stage: "answer",
        reason: "transport",
      },
    });
  });
  await page.goto(origin + "/#mock");
  const button = page.locator("#run");
  await expect(button).toHaveText("메시지 2개 전송");
  await page.selectOption("#fault", "missing");
  await button.click();
  await expect(page.locator("#receipt")).toContainText(
    "답변 #1234567890123456790",
  );
  await expect(page.locator("#decision")).toHaveText("배포 차단 · 회귀");
  await expect(page.locator("#tickets")).toHaveText("0건");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await button.click();
  await expect(button).toHaveText("세션 중단");
  await expect(button).toBeDisabled();
  await expect(page.locator("#reply")).toBeHidden();
  await expect(page.locator("#decision")).toHaveText("검증 중단");
  await expect(page.locator("#receipt")).toHaveText("미확인");
  await expect(page.locator("#tickets")).toHaveText("—");
  expect(sent).toBe(2);
});
