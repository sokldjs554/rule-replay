import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  use: {
    baseURL: "http://127.0.0.1:3191",
    launchOptions: { executablePath: process.env.CHROMIUM_PATH || undefined },
  },
  projects: [
    { name: "desktop", use: { viewport: { width: 1440, height: 1000 } } },
    { name: "mobile", use: { viewport: { width: 390, height: 844 } } },
  ],
  webServer: [
    {
      command: "uv run --frozen python -m rule_replay.showcase --serve 3192",
      cwd: "..",
      url: "http://127.0.0.1:3192/",
    },
    {
      command:
        "make init && uv run --frozen uvicorn rule_replay.api:app --host 127.0.0.1 --port 8791",
      cwd: "..",
      url: "http://127.0.0.1:8791/healthz",
      env: { DATABASE_URL: "sqlite:///./browser-tests.db" },
    },
    {
      env: { RR_API_TARGET: "http://127.0.0.1:8791" },
      command: "npm run dev -- --port 3191",
      url: "http://127.0.0.1:3191",
    },
  ],
});
