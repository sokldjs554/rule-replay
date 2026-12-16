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
    const file = join(root, name);
    // Managed Chromium disallows file: URLs. CI uses the local extracted HTML directly.
    if (process.env.RR_MOCK_OFFLINE_ORIGIN) {
      const url = "http://offline.test/" + name;
      await page.route(url, (route) =>
        route.fulfill({ path: file, contentType: "text/html" }),
      );
      await page.goto(url);
    } else await page.goto(pathToFileURL(file).href);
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
    await page.getByText("다른 사례", { exact: true }).click();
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
