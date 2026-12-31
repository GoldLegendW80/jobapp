import { Download } from "lucide-react";

import { SettingsSection } from "@/components/shared/profile/settings-frame";
import { Button } from "@/components/ui/button";
import { useInstallWay, type InstallWay } from "@/hooks/use-pwa";
import { askToInstall } from "@/lib/pwa";

const STEPS: Record<Exclude<InstallWay, "prompt">, string> = {
  installed: "jobapp is installed on this device.",
  ios: "In Safari, tap Share, then Add to Home Screen. You sign in once more in the installed app.",
  mac: "In Safari, open the File menu, then choose Add to Dock. You may have to sign in once more in the installed app.",
  menu: "Open your browser's menu and choose Install app, or Add to Home screen. If there is no such entry, open jobapp in Chrome or Edge.",
};

/** Account page, "Install jobapp": the browser's own question where it offers one, else the steps. */
export function InstallCard() {
  const way = useInstallWay();
  return (
    <div id="install">
      <SettingsSection
        title="Install jobapp"
        description="Its own icon and window, on a phone or a computer. It opens even without a connection, but your jobs and applications need one: they are never stored on the device."
      >
        {way === "prompt" ? (
          <Button
            className="w-fit"
            onClick={() => {
              void askToInstall();
            }}
          >
            <Download aria-hidden="true" />
            Install
          </Button>
        ) : (
          <p className="text-sm">{STEPS[way]}</p>
        )}
      </SettingsSection>
    </div>
  );
}
