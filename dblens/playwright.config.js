import { defineConfig } from "@playwright/test";
import { randomBytes } from "node:crypto";
process.env.TEST_PASSWORD ||= randomBytes(18).toString("hex");
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 45000,
  webServer: [
    {
      command: "cd .. && uv run python -m tests.browser_server",
      url: "http://127.0.0.1:18090/health",
    },
    {
      command:
        "npm exec vite -- preview --host 127.0.0.1 --port 15173 --mode e2e",
      url: "http://127.0.0.1:15173",
    },
  ],
  use: { baseURL: "http://127.0.0.1:15173" },
});
