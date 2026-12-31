import { useSyncExternalStore } from "react";

import { onPwaChange, pwaState, type PwaState } from "@/lib/pwa";

import { useMediaQuery } from "./use-media-query";

export function usePwa(): PwaState {
  return useSyncExternalStore(onPwaChange, pwaState);
}

function onConnection(listener: () => void): () => void {
  window.addEventListener("online", listener);
  window.addEventListener("offline", listener);
  return () => {
    window.removeEventListener("online", listener);
    window.removeEventListener("offline", listener);
  };
}

/** False when the device has no network at all; true says nothing about the server. */
export function useOnline(): boolean {
  return useSyncExternalStore(onConnection, () => navigator.onLine);
}

/**
 * How this browser installs the app: it already runs as one (`installed`), the browser offers it
 * (`prompt`), by hand in Safari on an iPhone or iPad (`ios`) or on a Mac (`mac`), or from the
 * browser's own menu when it has the entry (`menu`).
 */
export type InstallWay = "installed" | "prompt" | "ios" | "mac" | "menu";

export function useInstallWay(): InstallWay {
  const { installPrompt, justInstalled } = usePwa();
  const standalone = useMediaQuery("(display-mode: standalone)");
  if (standalone || justInstalled || iosStandalone()) return "installed";
  if (installPrompt) return "prompt";
  return installWayOf(navigator.userAgent, navigator.maxTouchPoints);
}

function iosStandalone(): boolean {
  return (navigator as { standalone?: boolean }).standalone === true;
}

/** From the browser's name alone, when it makes no offer. An iPad says it is a Mac, with touch. */
export function installWayOf(
  userAgent: string,
  touchPoints: number,
): "ios" | "mac" | "menu" {
  const mac = /Macintosh/.test(userAgent);
  if (/iPhone|iPad|iPod/.test(userAgent) || (mac && touchPoints > 1))
    return "ios";
  const safari =
    /Safari\//.test(userAgent) && !/Chrom|Edg|Firefox/.test(userAgent);
  return mac && safari ? "mac" : "menu";
}
