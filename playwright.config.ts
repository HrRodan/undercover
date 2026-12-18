import { defineConfig } from "@playwright/test";

const BASE_ENV: Record<string, string> = Object.fromEntries(
  Object.entries(process.env).filter(
    (entry): entry is [string, string] => typeof entry[1] === "string",
  ),
);

const STUB_AUTH_URL = "http://127.0.0.1:18004";
const STUB_JUDGE_URL = "http://127.0.0.1:18005";
const STUB_AGENT_URL = "http://127.0.0.1:18003";
const E2E_BACKEND_URL = "http://127.0.0.1:18000";
const STUB_AUTH_KEY = "sb_publishable_e2e_stub_key";
const E2E_API_KEY = "e2e-test-undercover-api-key-0123456789abcdef";

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/test-results",
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://localhost:15173",
    launchOptions: {
      executablePath: "/usr/bin/chromium",
    },
  },
  webServer: [
    {
      command: "uv run -m uvicorn e2e.stub_auth_service:app --port 18004",
      url: `${STUB_AUTH_URL}/health`,
      reuseExistingServer: false,
    },
    {
      command: "uv run -m uvicorn e2e.stub_judge_service:app --port 18005",
      url: `${STUB_JUDGE_URL}/health`,
      reuseExistingServer: false,
    },
    {
      command: "uv run -m uvicorn e2e.stub_agent_service:app --port 18003",
      url: `${STUB_AGENT_URL}/health`,
      reuseExistingServer: false,
    },
    {
      command: "uv run -m uvicorn backend.main:app --port 18000",
      url: `${E2E_BACKEND_URL}/api/health`,
      reuseExistingServer: false,
      env: {
        ...BASE_ENV,
        UNDERCOVER_AGENT: STUB_AGENT_URL,
        UNDERCOVER_API_KEY: E2E_API_KEY,
        VITE_SUPABASE_URL: STUB_AUTH_URL,
        OPENROUTER_DECISIONS_URL: STUB_JUDGE_URL,
        DATABASE_URL: "",
        LANGFUSE_TRACING_ENABLED: "false",
        UNDERCOVER_DB_PATH: "e2e/test-results/e2e_undercover.db",
      },
    },
    {
      command: "npx vite dashboard --port 15173 --strictPort",
      url: "http://localhost:15173",
      reuseExistingServer: false,
      env: {
        ...BASE_ENV,
        VITE_BACKEND_URL: E2E_BACKEND_URL,
        VITE_SUPABASE_URL: STUB_AUTH_URL,
        VITE_SUPABASE_PUBLISHABLE_KEY: STUB_AUTH_KEY,
      },
    },
  ],
});
