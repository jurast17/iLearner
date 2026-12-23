import type { Metadata } from "next";
import { Suspense } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { ModuleErrorBoundary } from "@/components/ui/ErrorBoundary";
import { ToastProvider } from "@/components/ui/ToastProvider";
import { LanguageProvider } from "@/lib/i18n";
import { ThemeProvider } from "@/lib/theme";
import "./globals.css";

export const metadata: Metadata = {
  title: "iLearner v1.0 — Local-First Academic Workspace",
  description:
    "One project. One shared context. Local academic workspace with Frutiger Aero visual polish and multi-provider AI integration.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="uk"
      data-theme="frutiger-aero"
      data-mode="light"
      data-accent="aqua"
      data-reduced-motion="false"
      suppressHydrationWarning
      className="h-full antialiased"
    >
      <body className="min-h-full">
        <Suspense fallback={<div className="min-h-screen aero-backdrop" />}>
          <ThemeProvider>
            <LanguageProvider>
              <ToastProvider>
                <ModuleErrorBoundary>
                  <AppShell>{children}</AppShell>
                </ModuleErrorBoundary>
              </ToastProvider>
            </LanguageProvider>
          </ThemeProvider>
        </Suspense>
      </body>
    </html>
  );
}
