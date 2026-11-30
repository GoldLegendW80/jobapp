import { KeyFigure } from "@/components/blocks/key-figure";

import type { ApplySettings } from "../api/settings-api";

/**
 * The top of the application settings: what Apply and a Like do, whether automatic applications
 * are paused, and the fit Full auto applies from, as the person saved them. Each is set in its
 * group below.
 */
export function ApplySettingsSummary({
  settings,
}: {
  settings: ApplySettings;
}) {
  const fullAuto = settings.mode_after_like === "full_auto";
  return (
    <section
      aria-label="Your application settings at a glance"
      className="grid grid-cols-2 gap-2 sm:gap-4 lg:grid-cols-4 [&_[data-slot=key-figure]>span]:text-2xl"
    >
      <KeyFigure
        label="When you click Apply"
        value={settings.review_before_send ? "You check first" : "Sent for you"}
      />
      <KeyFigure
        label="After a Like"
        value={fullAuto ? "Full auto" : "Review first"}
        note={
          fullAuto ? "Sent from your first Like" : "Waits for your approval"
        }
      />
      <KeyFigure
        label="Automatic applications"
        value={settings.paused ? "Paused" : "On"}
      />
      <KeyFigure
        label="Full auto applies from"
        value={settings.min_fit}
        note="fit score, 0 to 100"
      />
    </section>
  );
}
