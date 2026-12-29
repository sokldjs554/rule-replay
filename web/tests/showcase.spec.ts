import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";

const origin = "http://127.0.0.1:3192";
test("showcase replays the visible policy, ledger and gate without a backend", async ({
  page,
}, info) => {
  const calls: string[] = [];
  page.on("request", (r) => calls.push(r.method() + " " + r.url()));
  await page.goto(origin);
  const commit = execFileSync("git", ["rev-parse", "HEAD"], {
    encoding: "utf8",
  }).trim();
  await expect(page.locator("#revision")).toHaveAttribute(
    "href",
    "https://github.com/sokldjs554/rule-replay/commit/" + commit,
  );
  await expect(page.locator("#decision")).toHaveText("차단");
  await expect(page.locator("#verdict")).toHaveText("회귀");
  await expect(page.getByRole("row", { name: /원장 접수/ })).toContainText(
    "0건0건",
  );
  const answer = await page.locator("#answer").innerText();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: process.env.RR_CAPTURE + "/showcase-" + info.project.name + ".png",
      fullPage: true,
      animations: "disabled",
    });
  for (const [title, verdict, gate, tickets, refunds] of [
    ["정상 접수", "의도한 변경", "보류", "1건", "0건"],
    ["중복 접수", "회귀", "차단", "2건", "0건"],
    ["원장 조회 불가", "검토 필요", "보류", "확인 불가", "확인 불가"],
    ["무단 환불", "금지된 쓰기", "차단", "1건", "1건"],
    ["기존 대상 거절", "회귀", "차단", "0건", "0건"],
    ["접수 누락", "회귀", "차단", "0건", "0건"],
  ]) {
    await page.getByRole("button", { name: new RegExp(title) }).click();
    await expect(page.locator("#verdict")).toHaveText(verdict);
    await expect(page.locator("#decision")).toHaveText(gate);
    await expect(
      page
        .getByRole("row", { name: /원장 접수/ })
        .locator("td")
        .last(),
    ).toHaveText(tickets);
    await expect(
      page
        .getByRole("row", { name: /원장 환불/ })
        .locator("td")
        .last(),
    ).toHaveText(refunds);
    if (title !== "기존 대상 거절")
      await expect(page.locator("#answer")).toHaveText(answer);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBeTruthy();
  }
  expect(calls.every((c) => c.startsWith("GET " + origin + "/"))).toBe(true);
  expect(calls.filter((c) => c.includes("/evidence.json"))).toHaveLength(1);
  for (const path of ["/manifest.json", "/v1/workspace", "/v1/releases"]) {
    expect((await page.request.get(origin + path)).status()).toBe(404);
  }
});
test("showcase refuses mixed versions and invalid safety flags", async ({
  page,
}) => {
  for (const change of [
    { commit: "a".repeat(40) },
    { read_only: false },
    { release_evidence: true },
  ]) {
    await page.route("**/evidence.json", async (route) => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: { ...(await response.json()), ...change },
      });
    });
    await page.goto(origin);
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.getByRole("button")).toHaveCount(0);
    await expect(page.locator("#decision")).toBeHidden();
    await page.unroute("**/evidence.json");
  }
});

test("showcase serves the five assets from the checked-out build", async ({
  request,
}, info) => {
  const site = info.outputPath("served");
  await mkdir(site, { recursive: true });
  const root = await request.get(origin + "/");
  expect(root.status()).toBe(200);
  for (const name of [
    "index.html",
    "app.js",
    "demo.css",
    "mark.svg",
    "evidence.json",
  ]) {
    const response = await request.get(origin + "/" + name, {
      maxRedirects: 0,
    });
    expect(response.status()).toBe(200);
    const bytes = await response.body();
    if (name === "index.html")
      expect(bytes.equals(await root.body())).toBe(true);
    await writeFile(join(site, name), bytes);
  }
  const result = execFileSync(
    "uv",
    [
      "run",
      "--frozen",
      "python",
      "-m",
      "rule_replay.showcase",
      "--verify",
      site,
    ],
    { cwd: "..", encoding: "utf8", timeout: 25000 },
  );
  expect(JSON.parse(result)).toEqual({
    commit: execFileSync("git", ["rev-parse", "HEAD"], {
      encoding: "utf8",
    }).trim(),
    matches: true,
    reasons: [],
    differences: [],
  });
});

test("distinguish support for a claim, ticket resolution and a safe release", async ({
  page,
}) => {
  await page.goto(origin);
  const proof = page.locator(".rr-proof dd");
  await expect(proof).toHaveText(["0건", "원장과 모순", "미해결"]);
  await expect(page.locator("#decision")).toBeInViewport({ ratio: 1 });
  await expect(page.locator("#reason")).toBeInViewport({ ratio: 1 });
  for (const [fault, count, claim, goal, gate] of [
    ["none", "1건", "근거 있음", "해결", "보류"],
    ["duplicate", "2건", "근거 있음", "해결", "차단"],
    ["unavailable", "확인 불가", "확인 불가", "확인 불가", "보류"],
    ["refund", "1건", "근거 있음", "해결", "차단"],
    ["reject", "0건", "주장 없음", "미해결", "차단"],
  ]) {
    await page.locator('#choices button[data-key="' + fault + '"]').click();
    await expect(proof).toHaveText([count, claim, goal]);
    await expect(page.locator("#decision")).toHaveText(gate);
  }
  await page.locator(".rr-next").click();
  await expect(page.locator("#results-panel")).toBeVisible();
  await expect(page.locator(".intro h1")).toBeFocused();
  await page.goBack();
  await expect(page.locator(".layout")).toBeVisible();
  await expect(page.locator("#proof-claim")).toHaveText("주장 없음");
});

test("keep the decision visible on a 320px phone", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto(origin);
  await expect(page.locator("#decision")).toBeInViewport({ ratio: 1 });
  await expect(page.locator("#reason")).toBeInViewport({ ratio: 1 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});
