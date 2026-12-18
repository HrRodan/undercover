import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const STUB_AUTH_URL = "http://127.0.0.1:18004";
export const STUB_AGENT_URL = "http://127.0.0.1:18003";
export const TEST_PASSWORD = "test-handler-password";
export const E2E_API_KEY = "e2e-test-undercover-api-key-0123456789abcdef";
export const AGENT_API_HEADERS: Record<string, string> = {
  "X-API-Key": E2E_API_KEY,
};

export const DANA_EMAIL = "dana.whitfield@undercover.example";
export const MARCUS_EMAIL = "marcus.oyelaran@undercover.example";
export const LUKAS_EMAIL = "lukas.weber@undercover.example";

export async function getAuthHeaders(
  request: APIRequestContext,
  email: string = DANA_EMAIL,
): Promise<Record<string, string>> {
  const res = await request.post(
    `${STUB_AUTH_URL}/auth/v1/token?grant_type=password`,
    {
      data: { email, password: TEST_PASSWORD },
    },
  );
  expect(res.status()).toBe(200);
  const body = (await res.json()) as { access_token: string };
  return { Authorization: `Bearer ${body.access_token}` };
}

export async function signInAs(
  page: Page,
  email: string = DANA_EMAIL,
): Promise<void> {
  await page.goto("/");
  await expect(page.getByLabel("Handler Sign In")).toBeVisible();
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password").fill(TEST_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(
    page.getByRole("navigation", { name: "Main navigation" }),
  ).toBeVisible();
}

export async function signOutAndSignInAs(
  page: Page,
  email: string,
): Promise<void> {
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByLabel("Handler Sign In")).toBeVisible();
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password").fill(TEST_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(
    page.getByRole("navigation", { name: "Main navigation" }),
  ).toBeVisible();
}
