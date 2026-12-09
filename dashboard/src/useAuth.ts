import { useEffect, useState } from "react";
import { fetchCurrentHandler } from "./api";
import {
  type AuthSession,
  getCurrentSession,
  onAuthStateChange,
  signInWithPassword,
  signOut,
} from "./supabase";
import type { HandlerDetail, ThemePreference } from "./types";

const THEME_STORAGE_KEY = "undercover.themePreference";

function resolveErr(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message.trim()) return err.message;
  return fallback;
}

export function readStoredThemePreference(): ThemePreference {
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (raw === "light" || raw === "dark" || raw === "system") return raw;
  } catch {
    // Ignore storage restrictions.
  }
  return "light";
}

export function resolveEffectiveTheme(pref: ThemePreference): "light" | "dark" {
  if (pref === "light" || pref === "dark") return pref;
  if (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-color-scheme: dark)").matches
  ) {
    return "dark";
  }
  return "light";
}

export function useThemePreference() {
  const [themePref, setThemePref] = useState<ThemePreference>(
    readStoredThemePreference,
  );
  const [systemDark, setSystemDark] = useState<boolean>(() => {
    return resolveEffectiveTheme("system") === "dark";
  });
  const systemTheme: "light" | "dark" = systemDark ? "dark" : "light";
  const effectiveTheme: "light" | "dark" =
    themePref === "system" ? systemTheme : themePref;

  useEffect(() => {
    if (
      themePref !== "system" ||
      typeof window === "undefined" ||
      typeof window.matchMedia !== "function"
    ) {
      return;
    }
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = (event: MediaQueryListEvent) => {
      setSystemDark(event.matches);
    };
    mq.addEventListener("change", onChange);
    return () => {
      mq.removeEventListener("change", onChange);
    };
  }, [themePref]);

  useEffect(() => {
    document.documentElement.dataset.theme = effectiveTheme;
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, themePref);
    } catch {
      // Ignore storage restrictions.
    }
  }, [themePref, effectiveTheme]);

  return { themePref, setThemePref, effectiveTheme };
}

export function useHandlerAuth() {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [currentHandler, setCurrentHandler] = useState<HandlerDetail | null>(
    null,
  );
  const [authReady, setAuthReady] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [isSigningIn, setIsSigningIn] = useState(false);

  useEffect(() => {
    let active = true;
    void getCurrentSession()
      .then((initial) => {
        if (active) {
          setSession(initial);
          setAuthReady(true);
        }
      })
      .catch(() => {
        if (active) setAuthReady(true);
      });

    const unsubscribe = onAuthStateChange((nextSession) => {
      if (!active) return;
      setSession(nextSession);
      if (!nextSession) setCurrentHandler(null);
    });
    return () => {
      active = false;
      unsubscribe();
    };
  }, []);

  useEffect(() => {
    if (!session) return;
    let cancelled = false;
    void fetchCurrentHandler()
      .then((profile) => {
        if (!cancelled) {
          setCurrentHandler(profile);
          setAuthError(null);
        }
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setAuthError(
          resolveErr(
            err,
            "Your account could not be verified as a claims handler.",
          ),
        );
        void signOut().then(() => {
          if (!cancelled) {
            setSession(null);
            setCurrentHandler(null);
          }
        });
      });
    return () => {
      cancelled = true;
    };
  }, [session]);

  const handleSignIn = (email: string, password: string) => {
    setIsSigningIn(true);
    setAuthError(null);
    void signInWithPassword(email, password)
      .then((nextSession) => {
        setSession(nextSession);
      })
      .catch((err: unknown) => {
        setAuthError(
          resolveErr(err, "Sign-in failed. Check your credentials."),
        );
      })
      .finally(() => {
        setIsSigningIn(false);
      });
  };

  const handleSignOut = () => {
    void signOut().finally(() => {
      setSession(null);
      setCurrentHandler(null);
      setAuthError(null);
    });
  };

  return {
    session,
    currentHandler: session ? currentHandler : null,
    authReady,
    authError,
    isSigningIn,
    handleSignIn,
    handleSignOut,
  };
}
