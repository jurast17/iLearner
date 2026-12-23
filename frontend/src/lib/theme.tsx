"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useSyncExternalStore,
} from "react";

export type UiTheme = "frutiger-aero" | "clean";
export type ColorMode = "light" | "dark" | "system";
export type ResolvedColorMode = "light" | "dark";
export type AccentColor = "aqua" | "emerald" | "cyan" | "violet" | "amber" | "coral";

interface AppearanceState {
  theme: UiTheme;
  mode: ColorMode;
  accent: AccentColor;
  reducedMotion: boolean;
}

const DEFAULT_STATE: AppearanceState = {
  theme: "frutiger-aero",
  mode: "light",
  accent: "aqua",
  reducedMotion: false,
};

const STORAGE_KEY = "ilearner_appearance_v1";
const LEGACY_THEME_KEY = "ilearner_ui_theme";
const listeners = new Set<() => void>();

let isHydrated = false;
let currentState: AppearanceState = { ...DEFAULT_STATE };
let systemPrefersDark = false;

interface SnapshotValue {
  theme: UiTheme;
  mode: ColorMode;
  resolvedMode: ResolvedColorMode;
  accent: AccentColor;
  reducedMotion: boolean;
}

let cachedSnapshot: SnapshotValue = {
  theme: DEFAULT_STATE.theme,
  mode: DEFAULT_STATE.mode,
  resolvedMode: "light",
  accent: DEFAULT_STATE.accent,
  reducedMotion: DEFAULT_STATE.reducedMotion,
};

function normalizeTheme(raw: unknown): UiTheme {
  if (raw === "clean" || raw === "clean-light") return "clean";
  return "frutiger-aero";
}

function normalizeMode(raw: unknown): ColorMode {
  if (raw === "dark" || raw === "light" || raw === "system") return raw;
  return "light";
}

function normalizeAccent(raw: unknown): AccentColor {
  if (
    raw === "aqua" ||
    raw === "emerald" ||
    raw === "cyan" ||
    raw === "violet" ||
    raw === "amber" ||
    raw === "coral"
  ) {
    return raw;
  }
  return "aqua";
}

function computeResolvedMode(mode: ColorMode): ResolvedColorMode {
  if (mode === "dark") return "dark";
  if (mode === "light") return "light";
  return systemPrefersDark ? "dark" : "light";
}

function rebuildSnapshot(): void {
  cachedSnapshot = {
    theme: currentState.theme,
    mode: currentState.mode,
    resolvedMode: computeResolvedMode(currentState.mode),
    accent: currentState.accent,
    reducedMotion: currentState.reducedMotion,
  };
}

function applyDomAttributes(snap: SnapshotValue): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.dataset.theme = snap.theme;
  root.dataset.mode = snap.resolvedMode;
  root.dataset.accent = snap.accent;
  root.dataset.reducedMotion = snap.reducedMotion ? "true" : "false";
}

function readStoredAppearance(): AppearanceState {
  if (typeof window === "undefined") return { ...DEFAULT_STATE };
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<AppearanceState>;
      return {
        theme: normalizeTheme(parsed.theme),
        mode: normalizeMode(parsed.mode),
        accent: normalizeAccent(parsed.accent),
        reducedMotion: Boolean(parsed.reducedMotion),
      };
    }
    const legacy = window.localStorage.getItem(LEGACY_THEME_KEY);
    if (legacy) {
      return {
        ...DEFAULT_STATE,
        theme: normalizeTheme(legacy),
      };
    }
  } catch {
    // ignore storage errors
  }
  return { ...DEFAULT_STATE };
}

function hydrateAppearanceStore(): void {
  if (typeof window === "undefined" || isHydrated) return;
  isHydrated = true;
  try {
    systemPrefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  } catch {
    systemPrefersDark = false;
  }
  const next = readStoredAppearance();
  const changed =
    next.theme !== currentState.theme ||
    next.mode !== currentState.mode ||
    next.accent !== currentState.accent ||
    next.reducedMotion !== currentState.reducedMotion ||
    computeResolvedMode(next.mode) !== cachedSnapshot.resolvedMode;

  currentState = next;
  rebuildSnapshot();
  applyDomAttributes(cachedSnapshot);
  if (changed) {
    listeners.forEach((cb) => cb());
  }
}

function persistAndBroadcast(next: AppearanceState): void {
  isHydrated = true;
  currentState = next;
  rebuildSnapshot();
  applyDomAttributes(cachedSnapshot);
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      // ignore storage errors
    }
  }
  listeners.forEach((cb) => cb());
}

const SERVER_SNAPSHOT: SnapshotValue = {
  theme: "frutiger-aero",
  mode: "light",
  resolvedMode: "light",
  accent: "aqua",
  reducedMotion: false,
};

function getClientSnapshot(): SnapshotValue {
  return isHydrated ? cachedSnapshot : SERVER_SNAPSHOT;
}

function getServerSnapshot(): SnapshotValue {
  return SERVER_SNAPSHOT;
}

function subscribe(callback: () => void): () => void {
  listeners.add(callback);

  const onStorage = (event: StorageEvent) => {
    if (event.key === STORAGE_KEY) {
      currentState = readStoredAppearance();
      rebuildSnapshot();
      applyDomAttributes(cachedSnapshot);
      callback();
    }
  };

  let mediaQuery: MediaQueryList | null = null;
  const onMediaChange = (e: MediaQueryListEvent) => {
    systemPrefersDark = e.matches;
    if (currentState.mode === "system") {
      rebuildSnapshot();
      applyDomAttributes(cachedSnapshot);
      callback();
    }
  };

  if (typeof window !== "undefined") {
    window.addEventListener("storage", onStorage);
    try {
      mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
      mediaQuery.addEventListener("change", onMediaChange);
    } catch {
      mediaQuery = null;
    }
  }

  return () => {
    listeners.delete(callback);
    if (typeof window !== "undefined") {
      window.removeEventListener("storage", onStorage);
    }
    mediaQuery?.removeEventListener("change", onMediaChange);
  };
}

interface ThemeContextValue extends SnapshotValue {
  setTheme: (theme: UiTheme) => void;
  setMode: (mode: ColorMode) => void;
  setAccent: (accent: AccentColor) => void;
  setReducedMotion: (reduced: boolean) => void;
}

const ThemeContext = createContext<ThemeContextValue>({
  ...SERVER_SNAPSHOT,
  setTheme: () => {},
  setMode: () => {},
  setAccent: () => {},
  setReducedMotion: () => {},
});

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const snap = useSyncExternalStore(subscribe, getClientSnapshot, getServerSnapshot);

  useEffect(() => {
    const frameId = window.requestAnimationFrame(() => {
      hydrateAppearanceStore();
      applyDomAttributes(cachedSnapshot);
    });
    return () => window.cancelAnimationFrame(frameId);
  }, []);

  const setTheme = useCallback((theme: UiTheme) => {
    persistAndBroadcast({ ...currentState, theme });
  }, []);

  const setMode = useCallback((mode: ColorMode) => {
    persistAndBroadcast({ ...currentState, mode });
  }, []);

  const setAccent = useCallback((accent: AccentColor) => {
    persistAndBroadcast({ ...currentState, accent });
  }, []);

  const setReducedMotion = useCallback((reducedMotion: boolean) => {
    persistAndBroadcast({ ...currentState, reducedMotion });
  }, []);

  return (
    <ThemeContext.Provider
      value={{
        ...snap,
        setTheme,
        setMode,
        setAccent,
        setReducedMotion,
      }}
    >
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme(): ThemeContextValue {
  return useContext(ThemeContext);
}
