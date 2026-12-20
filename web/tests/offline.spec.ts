import { expect, test, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

async function save(page: Page, id: string, name: string, root: string) {
  const downloaded = page.waitForEvent("download");
  await page.locator("#" + id).click();
  const file = await downloaded;
  expect(file.suggestedFilename()).toBe(name);
  await file.saveAs(join(root, name));
}

async function openForm(page: Page, root: string, name: string) {
  const file = join(root, name);
  // Managed Chromium disallows file: URLs. CI uses the local extracted HTML directly.
  if (process.env.RR_MOCK_OFFLINE_ORIGIN) {
    const url = "http://offline.test/" + name;
    await page.route(url, (route) =>
      route.fulfill({ path: file, contentType: "text/html" }),
    );
    await page.goto(url);
  } else await page.goto(pathToFileURL(file).href);
}

test("complete two isolated offline ballots, restore progress and reconcile", async ({
  page,
}, info) => {
  test.setTimeout(60000);
  const root = info.outputPath("synthetic");
  mkdirSync(root, { recursive: true });
  const run = (...args: string[]) =>
    execFileSync(
      "uv",
      ["run", "--frozen", "python", "tests/offline_demo.py", root, ...args],
      { cwd: ".." },
    );
  run();
  const errors: string[] = [];
  page.on("pageerror", (err) => errors.push(err.message));
  const remote: string[] = [];
  page.on("request", (req) => {
    if (!req.isNavigationRequest()) remote.push(req.url());
  });
  page.on("dialog", (dialog) => dialog.accept());
  for (const seat of ["A", "B"]) {
    const name = "Rule-Replay-" + seat + ".html";
    await openForm(page, root, name);
    await expect(page.locator("#seat")).toHaveText("검토자 " + seat);
    await expect(page.locator("#count")).toHaveText("0 / 40건 완료");
    await expect(page.locator("#export")).toBeDisabled();
    await expect(page.locator("input:checked")).toHaveCount(0);
    await expect(page.locator("#steps button")).toHaveCount(40);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    const backup = join(root, "progress-a.json");
    if (seat === "B") {
      await page.locator("#file").setInputFiles(backup);
      await expect(page.locator("#status")).toContainText("같은 회차");
      await expect(page.locator("input:checked")).toHaveCount(0);
    }
    await page.getByText("승인", { exact: true }).first().click();
    await page.getByText("검토", { exact: true }).last().click();
    await page
      .locator("#similarity")
      .getByText("별개 요청", { exact: true })
      .click();
    await page.locator("#basis").fill("짧음");
    await expect(page.locator("#next")).toBeDisabled();
    await page.locator("#basis").fill("합성 입력을 검증합니다.");
    await expect(page.locator("#count")).toHaveText("1 / 40건 완료");
    if (seat === "A") {
      await save(page, "backup", "progress-a.json", root);
      await page.reload();
      await expect(page.locator("#count")).toHaveText("1 / 40건 완료");
      await page.locator("#clear").click();
      await expect(page.locator("#count")).toHaveText("0 / 40건 완료");
      await page.locator("#file").setInputFiles(backup);
      await expect(page.locator("#count")).toHaveText("1 / 40건 완료");
    }
    await page.locator("#jump").click();
    await expect(page.locator("#index")).toHaveText("사례 02");
    // Repeated input on generated test cases only.
    await page.evaluate(() => {
      for (let i = 1; i < 40; i++) {
        const click = (s: string) =>
          document.querySelector<HTMLElement>(s)!.click();
        click("input[name=old][value=승인]");
        click("input[name=new][value=검토]");
        click("input[value=independent]");
        const text = document.querySelector<HTMLTextAreaElement>("#basis")!;
        text.value = "합성 입력을 검증합니다.";
        text.dispatchEvent(new Event("input"));
        if (i < 39) click("#next");
      }
    });
    await expect(page.locator("#count")).toHaveText("40 / 40건 완료");
    await save(page, "export", seat.toLowerCase() + ".json", root);
  }
  run("validate");
  expect(errors).toEqual([]);
  expect(remote).toEqual([]);
});

test("clarify relationships and adjudicate only disputed policies", async ({
  page,
}, info) => {
  const root = info.outputPath("follow-up");
  mkdirSync(root, { recursive: true });
  const run = (cmd: string) =>
    execFileSync(
      "uv",
      ["run", "--frozen", "python", "tests/offline_demo.py", root, cmd],
      { cwd: ".." },
    );
  run("extra");
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("dialog", (dialog) => dialog.accept());
  await openForm(page, root, "Rule-Replay-Compare-A.html");
  await expect(page.locator("#policyForm")).toBeHidden();
  await expect(page.locator("#pairs article")).toHaveCount(3);
  await expect(page.locator("input:checked")).toHaveCount(0);
  await expect(page.locator("#steps button")).toHaveText(["2", "5", "11"]);
  await expect(page.locator("#instructions")).toContainText(
    "판단 보류도 유효한 응답",
  );
  await page.locator("#examples>summary").click();
  await page.locator("#examples details summary").last().click();
  await expect(page.locator("#examples details p").last()).toBeVisible();
  await page.locator("#examples>summary").click();
  const widthOk = () =>
    page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
  expect(await widthOk()).toBe(true);
  if (process.env.RR_CAPTURE)
    await page.screenshot({
      path: join(
        process.env.RR_CAPTURE,
        "compare-" + info.project.name + ".png",
      ),
      fullPage: true,
    });
  const row = page.locator("#pairs article");
  await row.nth(0).getByText("판단 보류", { exact: true }).click();
  await page.locator("#jump").click();
  await expect(row.nth(1)).toBeFocused();
  await row.nth(1).getByText("별개 요청", { exact: true }).click();
  await row.nth(2).getByText("별개 요청", { exact: true }).click();
  await expect(page.locator("#export")).toBeDisabled();
  await page
    .locator("#reason")
    .fill("질문에서 주문을 식별할 수 있는지 확인했습니다.");
  await page.locator("#confirm").check();
  await expect(page.locator("#export")).toBeEnabled();
  await save(page, "backup", "progress-clarify-a.json", root);
  await page.locator("#clear").click();
  await page
    .locator("#file")
    .setInputFiles(join(root, "progress-clarify-a.json"));
  await expect(page.locator("#count")).toHaveText("3 / 3건 완료");
  await expect(page.locator("#confirm")).not.toBeChecked();
  await page.locator("#confirm").check();
  await save(page, "finishDownload", "clarify-a.json", root);
  await openForm(page, root, "Rule-Replay-Arbiter.html");
  await page
    .locator("#file")
    .setInputFiles(join(root, "progress-clarify-a.json"));
  await expect(page.locator("#status")).toContainText("같은 회차");
  await expect(page.locator("#steps button")).toHaveText(["2", "10"]);
  await expect(page.locator("#elapsed")).toContainText("일 경과");
  await expect(page.locator("input:checked")).toHaveCount(0);
  expect(await widthOk()).toBe(true);
  for (const key of ["new", "old"]) {
    await expect(page.locator("#votes fieldset:visible")).toHaveCount(1);
    await expect(
      page.locator("#votes fieldset:visible input").first(),
    ).toHaveAttribute("name", key);
    await page
      .locator("#votes fieldset:visible")
      .getByText("검토", { exact: true })
      .click();
    await page
      .locator("#similarity")
      .getByText("별개 요청", { exact: true })
      .click();
    await page.locator("#basis").fill("합성 사례의 기한을 확인했습니다.");
    await page.locator("#next").click();
  }
  await expect(page.locator("#export")).toBeDisabled();
  await page.locator("#confirm").check();
  await save(page, "finishDownload", "decisions.json", root);
  run("check-extra");
  expect(errors).toEqual([]);
});

test("blind trace ballots stay offline and join across reviewer order", async ({
  page,
}, info) => {
  test.setTimeout(60000);
  const root = info.outputPath("trace");
  const run = (...args: string[]) =>
    execFileSync(
      "uv",
      [
        "run",
        "--frozen",
        "python",
        "-m",
        "rule_replay.holdout.trace_review",
        ...args,
      ],
      { cwd: ".." },
    ).toString();
  run("prepare", root);
  const requests: string[] = [];
  const errors: string[] = [];
  page.on("request", (req) => {
    if (!req.isNavigationRequest()) requests.push(req.url());
  });
  page.on("pageerror", (err) => errors.push(err.message));
  for (const seat of ["A", "B"]) {
    await openForm(page, root, "Rule-Replay-Trace-" + seat + ".html");
    await expect(page.locator("#seat")).toContainText("검토자 " + seat);
    await expect(page.locator("section")).toHaveCount(6);
    await expect(page.locator("#progress")).toContainText("0 / 6");
    await expect(page.locator("body")).not.toContainText("undefined");
    await expect(page.locator("input:checked")).toHaveCount(0);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    const cases = page.locator("section");
    for (let i = 0; i < 6; i++) {
      const row = cases.nth(i);
      await row
        .getByLabel(["같은 사례", "판단 보류", "다른 사례"][i % 3], {
          exact: true,
        })
        .check();
      const reason = row.locator("textarea");
      await reason.fill("  ");
      await expect(page.locator("#export")).toBeDisabled();
      await reason.fill("공개 모의 응답 " + i);
    }
    await expect(page.locator("#progress")).toContainText("6 / 6");
    await save(
      page,
      "export",
      "trace-votes-" + seat.toLowerCase() + ".json",
      root,
    );
  }
  expect(
    run(
      "check",
      join(root, "trace-votes-b.json"),
      join(root, "trace-votes-a.json"),
    ),
  ).toContain("회차 일치");
  expect(
    run(
      "resolve",
      join(root, "trace-votes-a.json"),
      join(root, "trace-votes-b.json"),
    ),
  ).toContain("모의 판정 완료");
  expect(requests).toEqual([]);
  expect(errors).toEqual([]);
});

test("independent trace key keeps abstentions distinct and resumes per reviewer", async ({
  page,
}, info) => {
  test.setTimeout(90000);
  const root = info.outputPath("key34");
  const run = (...args: string[]) =>
    execFileSync(
      "uv",
      [
        "run",
        "--frozen",
        "python",
        "-m",
        "rule_replay.holdout.trace_key",
        ...args,
      ],
      { cwd: ".." },
    ).toString();
  run("prepare", root);
  const remote: string[] = [],
    errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("request", (r) => {
    if (!r.isNavigationRequest()) remote.push(r.url());
  });
  for (const seat of ["A", "B"]) {
    const name = "Rule-Replay-Key-" + seat + ".html";
    await openForm(page, root, name);
    const output = page.locator("#save");
    await expect(page.locator("#seat")).toContainText("검토자 " + seat);
    await expect(page.locator("#count")).toHaveText("0 / 4건 작성");
    await expect(output).toBeDisabled();
    await expect(page.locator("input:checked")).toHaveCount(0);
    if (seat === "B") {
      await page
        .locator("#file")
        .setInputFiles(join(root, "progress-key-a.json"));
      await expect(page.locator("#status")).toContainText(
        "이 양식의 중간 저장 파일",
      );
    }
    if (seat === "A" && process.env.RR_CAPTURE)
      await page.screenshot({
        path:
          process.env.RR_CAPTURE + "/key-trip-" + info.project.name + ".png",
        fullPage: true,
      });
    await page.getByLabel("확인 불가", { exact: true }).check();
    await page.locator("#next").click();
    const backup = "progress-key-" + seat.toLowerCase() + ".json";
    await save(page, "backup", backup, root);
    await page.reload();
    await page.locator("#file").setInputFiles(join(root, backup));
    await expect(page.locator("#count")).toHaveText("1 / 4건 작성");
    await expect(page.locator("#number")).toHaveText("사례 2");
    await page.getByLabel("판단 보류", { exact: true }).check();
    await page.locator("#missing").click();
    await expect(page.locator("#title")).toContainText("동의 이력");
    if (seat === "A" && process.env.RR_CAPTURE)
      await page.screenshot({
        path:
          process.env.RR_CAPTURE + "/key-consent-" + info.project.name + ".png",
        fullPage: true,
      });
    await page.getByLabel("위반 사건 선택", { exact: true }).check();
    await page.getByLabel("삭제 확인", { exact: true }).check();
    await expect(page.locator("#count")).toHaveText("2 / 4건 작성");
    await page.locator("#numbers input").first().check();
    await expect(page.locator("#count")).toHaveText("3 / 4건 작성");
    await expect(page.locator("body")).not.toContainText("undefined");
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
    await page.locator("#next").click();
    await page.getByLabel("위반 없음", { exact: true }).check();
    await page
      .getByRole("group", { name: "삭제 결과", exact: true })
      .getByLabel("판단 보류")
      .check();
    await expect(output).toBeEnabled();
    await save(page, "save", "trace-key-" + seat.toLowerCase() + ".json", root);
  }
  expect(
    run(
      "check",
      join(root, "trace-key-b.json"),
      join(root, "trace-key-a.json"),
    ),
  ).toContain("6 항목");
  expect(errors).toEqual([]);
  expect(remote).toEqual([]);
});
