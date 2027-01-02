import { useEffect, useRef } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";

import { useKeepNotificationsOn } from "@/features/account/api/use-notifications";
import { useOnline, usePwa } from "@/hooks/use-pwa";
import { onOpenPage } from "@/lib/pwa";

/**
 * What every page says about the app itself, as notices that stay until they no longer hold: the
 * device is offline, or a newer version is ready. The person reloads when they choose, so nothing
 * they are typing is lost. The page of a notification they click opens here too.
 */
export function AppNotices() {
  const online = useOnline();
  const { updateReady } = usePwa();
  const wasOffline = useRef(false);
  const navigate = useNavigate();
  useKeepNotificationsOn();

  useEffect(
    () =>
      onOpenPage((path) => {
        void navigate(path);
      }),
    [navigate],
  );

  useEffect(() => {
    if (!online) {
      wasOffline.current = true;
      toast.warning("You are offline", {
        id: "offline",
        duration: Infinity,
        description:
          "What is on screen may be out of date, and nothing you do is sent until you are back online.",
      });
    } else if (wasOffline.current) {
      wasOffline.current = false;
      toast.dismiss("offline");
      toast.success("You are back online.");
    }
  }, [online]);

  useEffect(() => {
    if (!updateReady) return;
    toast.info("A new version of jobapp is ready", {
      id: "update",
      duration: Infinity,
      description: "Save what you are writing, then reload.",
      action: {
        label: "Reload",
        onClick: () => {
          window.location.reload();
        },
      },
    });
  }, [updateReady]);

  return null;
}
