"use client";

import React, { useEffect } from "react";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "outline";
type ButtonSize = "sm" | "md" | "icon";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

export function Button({
  className,
  variant = "primary",
  size = "md",
  type = "button",
  ...props
}: ButtonProps) {
  const variantClasses: Record<ButtonVariant, string> = {
    primary: "aqua-btn-primary",
    secondary: "aqua-btn-secondary",
    outline: "aqua-btn-outline",
    ghost: "aqua-btn-ghost",
    danger: "aqua-btn-danger",
  };

  const sizeClasses: Record<ButtonSize, string> = {
    sm: "h-8 px-3 text-xs gap-1.5",
    md: "h-9 px-4 text-sm gap-2",
    icon: "h-8 w-8 p-0 justify-center",
  };

  return (
    <button
      type={type}
      className={cn(
        "inline-flex items-center justify-center font-medium rounded-[var(--radius-control)] focus:outline-none focus:ring-2 focus:ring-[var(--accent-glow)] disabled:opacity-50 disabled:pointer-events-none cursor-pointer",
        variantClasses[variant],
        sizeClasses[size],
        className
      )}
      {...props}
    />
  );
}

export function Input({
  className,
  ...props
}: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "aqua-input w-full h-9 px-3 text-sm rounded-[var(--radius-control)] placeholder:text-[var(--text-muted)] disabled:opacity-60",
        className
      )}
      {...props}
    />
  );
}

export function Textarea({
  className,
  ...props
}: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      className={cn(
        "aqua-input w-full px-3 py-2 text-sm rounded-[var(--radius-control)] placeholder:text-[var(--text-muted)] disabled:opacity-60",
        className
      )}
      {...props}
    />
  );
}

export function Select({
  className,
  ...props
}: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn(
        "aqua-input h-9 px-2.5 text-sm rounded-[var(--radius-control)] disabled:opacity-60",
        className
      )}
      {...props}
    />
  );
}

export function Card({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("aero-card", className)} {...props} />;
}

export function AeroGlassPanel({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn("aero-glass-panel border rounded-[var(--radius-panel)]", className)}
      {...props}
    />
  );
}

type BadgeVariant = "neutral" | "accent" | "success" | "warning" | "danger";

export function Badge({
  className,
  variant = "neutral",
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & { variant?: BadgeVariant }) {
  const styles: Record<BadgeVariant, string> = {
    neutral: "bg-[var(--surface-toolbar)] text-[var(--text-secondary)] border-[var(--border-subtle)]",
    accent: "bg-[var(--accent-glow)] text-[var(--accent-primary)] border-[var(--accent-border)]",
    success: "bg-[var(--status-success-bg)] text-[var(--status-success)] border-[var(--status-success-border)]",
    warning: "bg-[var(--status-warning-bg)] text-[var(--status-warning)] border-[var(--status-warning-border)]",
    danger: "bg-[var(--status-danger-bg)] text-[var(--status-danger)] border-[var(--status-danger-border)]",
  };
  return (
    <span
      className={cn(
        "glossy-badge inline-flex items-center gap-1 px-2.5 py-0.5 text-xs font-medium rounded-full border",
        styles[variant],
        className
      )}
      {...props}
    />
  );
}

export function ShimmerProgressBar({
  value = 0,
  indeterminate = false,
  className,
}: {
  value?: number;
  indeterminate?: boolean;
  className?: string;
}) {
  const clamped = indeterminate ? 100 : Math.max(0, Math.min(100, value));
  return (
    <div
      className={cn("vista-progress-track h-2.5 w-full", className)}
      role="progressbar"
      aria-valuenow={indeterminate ? undefined : Math.round(clamped)}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      <div
        className={cn("vista-progress-fill", indeterminate ? "opacity-90" : "")}
        style={{ width: `${clamped}%` }}
      />
    </div>
  );
}

export interface SegmentedTabItem<T extends string> {
  id: T;
  label: string;
  icon?: React.ReactNode;
}

export function SegmentedTabs<T extends string>({
  items,
  activeId,
  onChange,
  className,
}: {
  items: SegmentedTabItem<T>[];
  activeId: T;
  onChange: (id: T) => void;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "aqua-segmented inline-flex flex-wrap items-center gap-0.5 rounded-[var(--radius-control)] p-0.5",
        className
      )}
    >
      {items.map((item) => {
        const isActive = item.id === activeId;
        return (
          <button
            key={item.id}
            type="button"
            onClick={() => onChange(item.id)}
            className={cn(
              "px-2.5 py-1 text-xs font-medium rounded-[var(--radius-control)] flex items-center gap-1.5 cursor-pointer transition-colors",
              isActive
                ? "aqua-segmented-active"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--surface-glass-hover)]"
            )}
          >
            {item.icon}
            <span>{item.label}</span>
          </button>
        );
      })}
    </div>
  );
}

interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: React.ReactNode;
  maxWidthClass?: string;
}

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  maxWidthClass = "max-w-lg",
}: DialogProps) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-sky-950/35 backdrop-blur-[2px] p-4"
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className={cn("w-full aero-window-dialog overflow-hidden", maxWidthClass)}>
        <div className="flex items-start justify-between gap-4 border-b border-[var(--border-subtle)] aero-chrome px-5 py-3.5">
          <div>
            <h2 className="text-base font-semibold text-[var(--text-primary)]">{title}</h2>
            {description ? (
              <p className="mt-0.5 text-xs text-[var(--text-secondary)]">{description}</p>
            ) : null}
          </div>
          <Button variant="ghost" size="icon" onClick={onClose} aria-label="Close dialog">
            <X className="h-4 w-4" />
          </Button>
        </div>
        <div className="p-5 bg-[var(--surface-window)]">{children}</div>
      </div>
    </div>
  );
}
