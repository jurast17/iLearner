import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function isTauriDesktop(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatRelativeDate(iso: string, locale?: "uk" | "en"): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const intlLocale = locale === "uk" ? "uk-UA" : locale === "en" ? "en-US" : undefined;
  return date.toLocaleString(intlLocale, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export const ACADEMIC_MODE_LABELS: Record<string, string> = {
  coursework: "Coursework",
  essay: "Essay",
  scientific_paper: "Scientific Paper",
  report: "Report",
  general: "General",
};

export const AGENT_ROLE_LABELS: Record<string, { label: string; description: string }> = {
  general: { label: "General", description: "Default assistant fallback for project Q&A" },
  research: { label: "Research", description: "Source synthesis and literature questions" },
  writing: { label: "Writing", description: "Academic drafting and structuring" },
  evaluation: { label: "Evaluation", description: "Critique, rubric checks, and clarity review" },
  creative: { label: "Creative", description: "Brainstorming angles and outlines" },
};
