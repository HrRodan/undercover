import { createClient, type SupabaseClient } from "@supabase/supabase-js";

export interface AuthSession {
  accessToken: string;
  email: string;
}

export interface AuthProvider {
  getSession: () => Promise<AuthSession | null>;
  signInWithPassword: (email: string, password: string) => Promise<AuthSession>;
  signOut: () => Promise<void>;
  onAuthStateChange: (
    callback: (session: AuthSession | null) => void,
  ) => () => void;
}

let cachedClient: SupabaseClient | null = null;
let cachedAccessToken: string | null = null;
let testProvider: AuthProvider | null = null;

function readEnv(key: "VITE_SUPABASE_URL" | "VITE_SUPABASE_PUBLISHABLE_KEY") {
  const env = import.meta.env as Record<string, string | undefined>;
  return (env[key] ?? "").trim();
}

function getSupabaseClient(): SupabaseClient {
  if (cachedClient !== null) return cachedClient;
  const url = readEnv("VITE_SUPABASE_URL");
  const key = readEnv("VITE_SUPABASE_PUBLISHABLE_KEY");
  if (!url || !key) {
    throw new Error(
      "Supabase sign-in is not configured. Set VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY.",
    );
  }
  cachedClient = createClient(url, key, {
    auth: {
      persistSession: true,
      autoRefreshToken: true,
      detectSessionInUrl: false,
    },
  });
  return cachedClient;
}

export function getAccessToken(): string | null {
  return cachedAccessToken;
}

export function setAccessToken(token: string | null): void {
  cachedAccessToken = token;
}

export function setAuthProviderForTests(provider: AuthProvider | null): void {
  testProvider = provider;
  cachedAccessToken = null;
}

export async function getCurrentSession(): Promise<AuthSession | null> {
  if (testProvider !== null) {
    const session = await testProvider.getSession();
    cachedAccessToken = session?.accessToken ?? null;
    return session;
  }
  const url = readEnv("VITE_SUPABASE_URL");
  const key = readEnv("VITE_SUPABASE_PUBLISHABLE_KEY");
  if (!url || !key) return null;

  const client = getSupabaseClient();
  const { data } = await client.auth.getSession();
  const session = data.session;
  if (!session?.access_token) {
    cachedAccessToken = null;
    return null;
  }
  cachedAccessToken = session.access_token;
  return {
    accessToken: session.access_token,
    email: session.user.email ?? "",
  };
}

export async function signInWithPassword(
  email: string,
  password: string,
): Promise<AuthSession> {
  if (testProvider !== null) {
    const session = await testProvider.signInWithPassword(email, password);
    cachedAccessToken = session.accessToken;
    return session;
  }
  const client = getSupabaseClient();
  const { data, error } = await client.auth.signInWithPassword({
    email: email.trim(),
    password,
  });
  if (error) {
    throw new Error(
      error.message || "Invalid email address or password. Please try again.",
    );
  }
  const accessToken = data.session.access_token;
  if (!accessToken) {
    throw new Error("Sign-in succeeded without an access token.");
  }
  cachedAccessToken = accessToken;
  return {
    accessToken,
    email: data.session.user.email ?? email.trim(),
  };
}

export async function signOut(): Promise<void> {
  cachedAccessToken = null;
  if (testProvider !== null) {
    await testProvider.signOut();
    return;
  }
  const url = readEnv("VITE_SUPABASE_URL");
  const key = readEnv("VITE_SUPABASE_PUBLISHABLE_KEY");
  if (!url || !key) return;
  const client = getSupabaseClient();
  await client.auth.signOut();
}

export function onAuthStateChange(
  callback: (session: AuthSession | null) => void,
): () => void {
  if (testProvider !== null) {
    return testProvider.onAuthStateChange((session) => {
      cachedAccessToken = session?.accessToken ?? null;
      callback(session);
    });
  }
  const url = readEnv("VITE_SUPABASE_URL");
  const key = readEnv("VITE_SUPABASE_PUBLISHABLE_KEY");
  if (!url || !key) {
    return () => undefined;
  }
  const client = getSupabaseClient();
  const { data } = client.auth.onAuthStateChange((_event, session) => {
    if (!session?.access_token) {
      cachedAccessToken = null;
      callback(null);
      return;
    }
    cachedAccessToken = session.access_token;
    callback({
      accessToken: session.access_token,
      email: session.user.email ?? "",
    });
  });
  return () => {
    data.subscription.unsubscribe();
  };
}
