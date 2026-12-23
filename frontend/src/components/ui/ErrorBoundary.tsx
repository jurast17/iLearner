"use client";

import React from "react";
import Link from "next/link";
import { AlertTriangle, RotateCcw } from "lucide-react";
import { Button, Card } from "@/components/ui/primitives";
import { useI18n } from "@/lib/i18n";

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string;
}

interface InnerErrorBoundaryProps {
  children: React.ReactNode;
  title: string;
  description: string;
  reloadLabel: string;
  homeLabel: string;
}

class ReactErrorBoundary extends React.Component<InnerErrorBoundaryProps, ErrorBoundaryState> {
  constructor(props: InnerErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false, errorMessage: "" };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      errorMessage: error?.message || "Unexpected rendering error.",
    };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="p-6 flex items-center justify-center min-h-[240px]">
          <Card className="p-6 max-w-lg w-full space-y-4">
            <div className="flex items-start gap-3">
              <div className="h-9 w-9 rounded-full bg-[var(--status-danger-bg)] text-[var(--status-danger)] flex items-center justify-center shrink-0">
                <AlertTriangle className="h-5 w-5" />
              </div>
              <div className="space-y-1">
                <h2 className="text-base font-semibold text-[var(--text-primary)]">
                  {this.props.title}
                </h2>
                <p className="text-xs text-[var(--text-secondary)]">
                  {this.props.description}
                </p>
                {this.state.errorMessage ? (
                  <p className="text-[11px] font-mono text-[var(--status-danger)] bg-[var(--status-danger-bg)] rounded px-2.5 py-1.5 mt-2">
                    {this.state.errorMessage}
                  </p>
                ) : null}
              </div>
            </div>
            <div className="flex items-center gap-2 justify-end">
              <Link href="/">
                <Button variant="outline" size="sm">
                  {this.props.homeLabel}
                </Button>
              </Link>
              <Button
                size="sm"
                onClick={() => this.setState({ hasError: false, errorMessage: "" })}
              >
                <RotateCcw className="h-3.5 w-3.5" />
                {this.props.reloadLabel}
              </Button>
            </div>
          </Card>
        </div>
      );
    }
    return this.props.children;
  }
}

export function ModuleErrorBoundary({
  children,
  resetKey,
}: {
  children: React.ReactNode;
  resetKey?: string;
}) {
  const { t } = useI18n();
  return (
    <ReactErrorBoundary
      key={resetKey}
      title={t("errorBoundary.title")}
      description={t("errorBoundary.description")}
      reloadLabel={t("errorBoundary.reloadModule")}
      homeLabel={t("errorBoundary.backToProjects")}
    >
      {children}
    </ReactErrorBoundary>
  );
}
