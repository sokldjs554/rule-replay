import { expect, test } from "@playwright/test";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

test("반품 검토표는 보류와 미작성을 구분하고 같은 회차만 복구한다", async ({
  page,
}, info) => {
  const file = info.outputPath("review.html");
  const data = {
    protocol: "return-key-52-v1",
    seat: "a",
    form: "practice",
    orders: ["general", "fresh"].map((product, i) => ({
      key: String(i),
      product,
      question: "연습 주문 " + (i + 1),
      times: [
        "2026-12-31 12:30:00",
        "2027-01-01 15:30:05",
        "2027-01-03 15:30:06",
      ],
    })),
  };
  const template = readFileSync(
    resolve("../src/rule_replay/holdout/form/return_key.html"),
    "utf8",
  );
  writeFileSync(file, template.replace("__PACKET__", JSON.stringify(data)));
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (req) => {
    if (!req.isNavigationRequest() && req.url().startsWith("http"))
      errors.push(req.url());
  });
  if (process.env.RR_MOCK_OFFLINE_ORIGIN) {
    const url = "http://offline.test/return-key.html";
    await page.route(url, (route) =>
      route.fulfill({ path: file, contentType: "text/html" }),
    );
    await page.goto(url);
  } else {
    await page.goto(pathToFileURL(file).href);
  }
  const button = (v: string, label: string) =>
    page.locator("#" + v).getByRole("button", { name: label });
  const download = async (id: string) => {
    const wait = page.waitForEvent("download");
    await page.locator("#" + id).click();
    const result = await wait;
    return {
      name: result.suggestedFilename(),
      text: readFileSync(await result.path(), "utf8"),
    };
  };
  await expect(page.locator("#send")).toBeDisabled();
  await expect(page.locator("#count")).toHaveText("0 / 4 선택");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await button("v7", "보류").click();
  await button("v8", "검토").click();
  const save = await download("save");
  expect(save.name).toBe("progress-return-key-a.json");
  const state = JSON.parse(save.text);
  expect(state.answers[0]).toEqual({ key: "0", v7: null, v8: "검토" });
  expect(state.answers[1]).toEqual({ key: "1" });
  await page.reload();
  const upload = (content: string) =>
    page.locator("#file").setInputFiles({
      name: "file.json",
      mimeType: "application/json",
      buffer: Buffer.from(content),
    });
  await upload(JSON.stringify({ ...state, seat: "b" }));
  await expect(page.locator("#msg")).toContainText("기존 기록은 유지");
  await upload(save.text);
  await expect(page.locator("#count")).toHaveText("2 / 4 선택");
  await expect(page.locator("#kind")).toHaveText("신선식품 품질 문제");
  await page.locator("#prev").click();
  await expect(button("v7", "보류")).toHaveAttribute("aria-pressed", "true");
  await page.locator("#missing").click();
  await button("v7", "승인").click();
  await expect(page.locator("#send")).toBeDisabled();
  await button("v8", "거절").click();
  const final = await download("send");
  expect(final.name).toBe("return-key-a.json");
  expect(JSON.parse(final.text)).toEqual({
    ...state,
    kind: "final",
    answers: [state.answers[0], { key: "1", v7: "승인", v8: "거절" }],
  });
  expect(errors).toEqual([]);
});
