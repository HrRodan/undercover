import { afterEach, describe, expect, it, vi } from "vitest";

const mockGetSession = vi.fn();
const mockSignInWithPassword = vi.fn();
const mockSignOut = vi.fn();
const mockOnAuthStateChange = vi.fn();
const mockCreateClient = vi.fn(() => ({
  auth: {
    getSession: mockGetSession,
    signInWithPassword: mockSignInWithPassword,
    signOut: mockSignOut,
    onAuthStateChange: mockOnAuthStateChange,
  },
}));

vi.mock("@supabase/supabase-js", () => ({
  createClient: mockCreateClient,
}));

describe("supabase auth client wrapper", () => {
  afterEach(() => {
    vi.clearAllMocks();
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it("handles missing env configuration gracefully", async () => {
    vi.stubEnv("VITE_SUPABASE_URL", "");
    vi.stubEnv("VITE_SUPABASE_PUBLISHABLE_KEY", "");
    const mod = await import("./supabase");

    expect(await mod.getCurrentSession()).toBeNull();
    expect(mod.getAccessToken()).toBeNull();
    await expect(mod.signInWithPassword("a@b.com", "pw")).rejects.toThrow(
      /not configured/,
    );
    await mod.signOut();
    const unsub = mod.onAuthStateChange(vi.fn());
    unsub();
  });

  it("delegates session, sign-in, sign-out, and auth state events to supabase-js", async () => {
    vi.stubEnv("VITE_SUPABASE_URL", "https://example.supabase.co");
    vi.stubEnv("VITE_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test");
    const mod = await import("./supabase");

    mockGetSession.mockResolvedValueOnce({
      data: {
        session: {
          access_token: "tok-initial",
          user: { email: "dana@undercover.example" },
        },
      },
    });
    const initial = await mod.getCurrentSession();
    expect(initial).toEqual({
      accessToken: "tok-initial",
      email: "dana@undercover.example",
    });
    expect(mod.getAccessToken()).toBe("tok-initial");

    mockGetSession.mockResolvedValueOnce({ data: { session: null } });
    expect(await mod.getCurrentSession()).toBeNull();
    expect(mod.getAccessToken()).toBeNull();

    mockSignInWithPassword.mockResolvedValueOnce({
      data: {
        session: {
          access_token: "tok-signed-in",
          user: { email: "dana@undercover.example" },
        },
      },
      error: null,
    });
    const signed = await mod.signInWithPassword(
      "dana@undercover.example",
      "pw",
    );
    expect(signed.accessToken).toBe("tok-signed-in");
    expect(mod.getAccessToken()).toBe("tok-signed-in");

    mockSignInWithPassword.mockResolvedValueOnce({
      data: { session: null },
      error: { message: "Invalid login credentials" },
    });
    await expect(
      mod.signInWithPassword("dana@undercover.example", "bad"),
    ).rejects.toThrow("Invalid login credentials");

    const unsubscribeSpy = vi.fn();
    type AuthCb = (
      event: string,
      session: { access_token: string; user: { email?: string } } | null,
    ) => void;
    const holder: { cb: AuthCb | null } = { cb: null };
    mockOnAuthStateChange.mockImplementationOnce((cb: AuthCb) => {
      holder.cb = cb;
      return { data: { subscription: { unsubscribe: unsubscribeSpy } } };
    });

    const listener = vi.fn();
    const unsub = mod.onAuthStateChange(listener);
    expect(holder.cb).not.toBeNull();
    holder.cb?.("SIGNED_IN", {
      access_token: "tok-event",
      user: { email: "lukas@undercover.example" },
    });
    expect(listener).toHaveBeenCalledWith({
      accessToken: "tok-event",
      email: "lukas@undercover.example",
    });
    holder.cb?.("SIGNED_OUT", null);
    expect(listener).toHaveBeenCalledWith(null);
    unsub();
    expect(unsubscribeSpy).toHaveBeenCalledTimes(1);

    mod.setAccessToken("manual-tok");
    expect(mod.getAccessToken()).toBe("manual-tok");
    await mod.signOut();
    expect(mockSignOut).toHaveBeenCalledTimes(1);
    expect(mod.getAccessToken()).toBeNull();
  });
});
