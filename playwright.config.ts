import { defineConfig } from "@playwright/test";

const BASE_ENV: Record<string, string> = Object.fromEntries(
  Object.entries(process.env).filter(
    (entry): entry is [string, string] => typeof entry[1] === "string",
  ),
);

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/test-results",
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://localhost:5173",
    launchOptions: {
      executablePath: "/usr/bin/chromium",
    },
  },
  webServer: [
    {
      command: "uv run -m uvicorn e2e.stub_agent_service:app --port 8003",
      url: "http://127.0.0.1:8003/health",
      reuseExistingServer: false,
    },
    {
      command: "uv run -m uvicorn backend.main:app --port 8000",
      url: "http://127.0.0.1:8000/api/health",
      reuseExistingServer: false,
      env: {
        ...BASE_ENV,
        UNDERCOVER_AGENT: "http://127.0.0.1:8003",
        DATABASE_URL: "",
        LANGFUSE_TRACING_ENABLED: "false",
        UNDERCOVER_DB_PATH: "e2e/test-results/e2e_undercover.db",
      },
    },
    {
      command: "npx vite dashboard --port 5173 --strictPort",
      url: "http://localhost:5173",
      reuseExistingServer: false,
    },
  ],
});
