"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useSyncExternalStore,
} from "react";
import en from "@/locales/en.json";
import uk from "@/locales/uk.json";

export type UiLocale = "uk" | "en";
type TranslationDict = typeof en;

const DICTIONARIES: Record<UiLocale, TranslationDict> = {
  en,
  uk,
};

const STORAGE_KEY = "ilearner_ui_locale";
const listeners = new Set<() => void>();
let isStoreHydrated = false;
let currentLocale: UiLocale = "uk";

function detectStoredOrBrowserLocale(): UiLocale {
  if (typeof window === "undefined") return "uk";
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored === "uk" || stored === "en") {
      return stored;
    }
    const nav = (window.navigator.language || "").toLowerCase();
    return nav.startsWith("en") ? "en" : "uk";
  } catch {
    return "uk";
  }
}

function hydrateClientLocaleStore(): void {
  if (isStoreHydrated || typeof window === "undefined") return;
  isStoreHydrated = true;
  const resolved = detectStoredOrBrowserLocale();
  if (resolved !== currentLocale) {
    currentLocale = resolved;
    document.documentElement.lang = resolved;
    listeners.forEach((cb) => cb());
  }
}

function getClientSnapshot(): UiLocale {
  return isStoreHydrated ? currentLocale : "uk";
}

function getServerSnapshot(): UiLocale {
  return "uk";
}

function subscribe(callback: () => void): () => void {
  listeners.add(callback);
  const onStorage = (event: StorageEvent) => {
    if (event.key === STORAGE_KEY && (event.newValue === "uk" || event.newValue === "en")) {
      isStoreHydrated = true;
      currentLocale = event.newValue;
      document.documentElement.lang = event.newValue;
      callback();
    }
  };
  if (typeof window !== "undefined") {
    window.addEventListener("storage", onStorage);
  }
  return () => {
    listeners.delete(callback);
    if (typeof window !== "undefined") {
      window.removeEventListener("storage", onStorage);
    }
  };
}

function writeClientLocale(next: UiLocale): void {
  isStoreHydrated = true;
  currentLocale = next;
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // ignore storage errors
    }
    document.documentElement.lang = next;
  }
  listeners.forEach((cb) => cb());
}

function lookupKey(dict: unknown, path: string): string | null {
  const parts = path.split(".");
  let current: unknown = dict;
  for (const part of parts) {
    if (current && typeof current === "object" && part in current) {
      current = (current as Record<string, unknown>)[part];
    } else {
      return null;
    }
  }
  return typeof current === "string" ? current : null;
}

export type Translator = (
  key: string,
  params?: Record<string, string | number>
) => string;

interface I18nContextValue {
  locale: UiLocale;
  setLocale: (locale: UiLocale) => void;
  t: Translator;
}

const I18nContext = createContext<I18nContextValue>({
  locale: "uk",
  setLocale: () => {},
  t: (key) => lookupKey(DICTIONARIES.uk, key) ?? key,
});

export function LanguageProvider({ children }: { children: React.ReactNode }) {
  const locale = useSyncExternalStore(subscribe, getClientSnapshot, getServerSnapshot);

  useEffect(() => {
    const frameId = window.requestAnimationFrame(() => {
      hydrateClientLocaleStore();
      document.documentElement.lang = locale;
    });
    return () => window.cancelAnimationFrame(frameId);
  }, [locale]);

  const setLocale = useCallback((next: UiLocale) => {
    writeClientLocale(next);
  }, []);

  const t = useCallback<Translator>(
    (key, params) => {
      const template =
        lookupKey(DICTIONARIES[locale], key) ??
        lookupKey(DICTIONARIES.en, key) ??
        key;
      if (!params) return template;
      return template.replace(/\{(\w+)\}/g, (_match, token: string) =>
        token in params ? String(params[token]) : `{${token}}`
      );
    },
    [locale]
  );

  return (
    <I18nContext.Provider value={{ locale, setLocale, t }}>
      {children}
    </I18nContext.Provider>
  );
}

export function useI18n(): I18nContextValue {
  return useContext(I18nContext);
}
