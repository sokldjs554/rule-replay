import { expect, test } from "@playwright/test";

test("require a project and forget credentials on workspace switch", async ({
  page,
}) => {
  // Model the authenticated boundary. The API suite exercises real cross-project requests.
  const token = "test-only-browser-key";
  const submitted: string[] = [];
  await page.route("**/v1/**", async (route) => {
    const req = route.request();
    const headers = req.headers();
    const name = headers["x-project"];
    if (
      !["alpha", "beta"].includes(name) ||
      headers.authorization !== "Bearer " + name + token
    ) {
      await route.fulfill({
        status: 403,
        json: { detail: "프로젝트 권한이 없습니다." },
      });
      return;
    }
    submitted.push(
      name + " " + req.method() + " " + new URL(req.url()).pathname,
    );
    delete headers.authorization;
    delete headers["x-project"];
    const response = await route.fetch({ headers });
    await route.fulfill({
      response,
      headers: {
        ...response.headers(),
        "x-project": name,
        "x-project-role": "owner",
      },
    });
  });
  await page.goto("/");
  const enter = async (name: string, secret: string) => {
    await page.getByLabel("프로젝트 ID").fill(name);
    await page.getByLabel("접근 토큰").fill(secret);
    await page.getByRole("button", { name: "프로젝트 열기" }).click();
  };
  await enter("alpha", "beta" + token);
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "일반 상품 반품 기한 연장" }),
  ).toHaveCount(0);
  for (const name of ["alpha", "beta"]) {
    await enter(name, name + token);
    await expect(
      page.getByRole("heading", { name: "일반 상품 반품 기한 연장" }),
    ).toBeVisible();
    const change = page.getByRole("button", { name: "프로젝트 전환" });
    await expect(change).toContainText(name);
    const menu = page.getByRole("button", { name: "메뉴 열기" });
    if (await menu.isVisible()) await menu.click();
    await page
      .getByRole("navigation")
      .getByText("정책 검토함", { exact: true })
      .click();
    await expect
      .poll(() => submitted.includes(name + " POST /v1/reviews"))
      .toBeTruthy();
    await expect
      .poll(() => page.evaluate(() => Object.keys(sessionStorage)))
      .toContain("rr.sandbox.reviewRounds." + name);
    expect(
      await page.evaluate(() =>
        JSON.stringify([
          sessionStorage,
          localStorage,
          location.href,
          document.cookie,
        ]),
      ),
    ).not.toContain(token);
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
    await change.click();
    await expect(page.getByLabel("접근 토큰")).toHaveValue("");
  }
});
