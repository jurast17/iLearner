"use client";

import React, { useEffect, useState, useSyncExternalStore } from "react";
import { Download, RefreshCw, Sparkles } from "lucide-react";
import type { Update } from "@tauri-apps/plugin-updater";
import {
  Badge,
  Button,
  Dialog,
  ShimmerProgressBar,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/ToastProvider";
import { useI18n } from "@/lib/i18n";
import { cn, isTauriDesktop } from "@/lib/utils";

const emptySubscribe = () => () => {};

function useIsTauriDesktop(): boolean {
  return useSyncExternalStore(emptySubscribe, isTauriDesktop, () => false);
}

export function UpdateManager() {
  const isDesktop = useIsTauriDesktop();
  const { t } = useI18n();
  const { pushToast } = useToast();

  const [checking, setChecking] = useState(false);
  const [availableUpdate, setAvailableUpdate] = useState<Update | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [downloadPhase, setDownloadPhase] = useState<"idle" | "downloading" | "installing">("idle");
  const [downloadPercent, setDownloadPercent] = useState(0);

  // Silent startup check when running inside Tauri desktop shell
  useEffect(() => {
    if (!isDesktop) return;
    let cancelled = false;

    void (async () => {
      try {
        const { check } = await import("@tauri-apps/plugin-updater");
        const update = await check();
        if (!update) return;
        if (cancelled) {
          void update.close();
          return;
        }
        setAvailableUpdate(update);
        setDialogOpen(true);
      } catch {
        // Silent fail when offline or before release endpoint is live
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [isDesktop]);

  if (!isDesktop) {
    return null;
  }

  const handleManualCheck = async () => {
    if (checking || installing) return;
    setChecking(true);
    try {
      const { check } = await import("@tauri-apps/plugin-updater");
      const update = await check();
      if (update) {
        if (availableUpdate && availableUpdate !== update) {
          void availableUpdate.close();
        }
        setAvailableUpdate(update);
        setDialogOpen(true);
      } else {
        pushToast(t("updater.upToDateToast"), "success");
      }
    } catch {
      pushToast(t("updater.checkErrorToast"), "info");
    } finally {
      setChecking(false);
    }
  };

  const handleInstallAndRestart = async () => {
    if (!availableUpdate || installing) return;
    setInstalling(true);
    setDownloadPhase("downloading");
    setDownloadPercent(0);

    let totalBytes = 0;
    let downloadedBytes = 0;

    try {
      await availableUpdate.downloadAndInstall((event) => {
        if (event.event === "Started") {
          totalBytes = event.data.contentLength ?? 0;
          downloadedBytes = 0;
          setDownloadPercent(0);
        } else if (event.event === "Progress") {
          downloadedBytes += event.data.chunkLength;
          if (totalBytes > 0) {
            setDownloadPercent(Math.min(100, Math.round((downloadedBytes / totalBytes) * 100)));
          }
        } else if (event.event === "Finished") {
          setDownloadPercent(100);
          setDownloadPhase("installing");
        }
      });

      const { relaunch } = await import("@tauri-apps/plugin-process");
      await relaunch();
    } catch {
      pushToast(t("updater.installErrorToast"), "error");
      setInstalling(false);
      setDownloadPhase("idle");
    }
  };

  return (
    <>
      <Button
        variant="secondary"
        size="sm"
        onClick={() => void handleManualCheck()}
        disabled={checking || installing}
        title={t("updater.checkButton")}
      >
        <RefreshCw className={cn("h-3.5 w-3.5", checking ? "animate-spin" : "")} />
        <span className="hidden lg:inline">
          {checking ? t("updater.checking") : t("updater.checkButton")}
        </span>
      </Button>

      <Dialog
        open={dialogOpen && Boolean(availableUpdate)}
        onClose={() => {
          if (!installing) setDialogOpen(false);
        }}
        title={t("updater.availableTitle", {
          version: availableUpdate?.version ?? "",
        })}
        description={t("updater.availableDesc")}
        maxWidthClass="max-w-md"
      >
        <div className="space-y-4">
          <div className="flex items-center justify-between gap-2">
            <Badge variant="accent">
              <Sparkles className="h-3 w-3" />
              v{availableUpdate?.version}
            </Badge>
            {availableUpdate?.currentVersion ? (
              <span className="text-xs text-[var(--text-muted)]">
                v{availableUpdate.currentVersion} → v{availableUpdate.version}
              </span>
            ) : null}
          </div>

          <div className="rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--surface-glass-hover)] p-3">
            <p className="text-xs font-semibold text-[var(--text-primary)] mb-1">
              {t("updater.releaseNotes")}
            </p>
            <p className="text-xs text-[var(--text-secondary)] whitespace-pre-wrap max-h-40 overflow-y-auto">
              {availableUpdate?.body?.trim() || t("updater.noReleaseNotes")}
            </p>
          </div>

          {installing ? (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
                <span>
                  {downloadPhase === "installing"
                    ? t("updater.installing")
                    : t("updater.downloading", { percent: downloadPercent })}
                </span>
              </div>
              <ShimmerProgressBar
                value={downloadPercent}
                indeterminate={downloadPhase === "installing" || downloadPercent === 0}
              />
            </div>
          ) : null}

          <div className="flex items-center justify-end gap-2 pt-1">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setDialogOpen(false)}
              disabled={installing}
            >
              {t("updater.laterButton")}
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => void handleInstallAndRestart()}
              disabled={installing}
            >
              <Download className="h-3.5 w-3.5" />
              {t("updater.installButton")}
            </Button>
          </div>
        </div>
      </Dialog>
    </>
  );
}
