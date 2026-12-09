import { type PillTone, StatusPill } from "@/components/blocks/status-pill";

import type { FlowStatus } from "../api/activity-api";
import { FLOW_STATUS_WORDS } from "../helpers/activity";

const TONES: Record<FlowStatus, PillTone> = {
  waiting: "neutral",
  queued: "neutral",
  running: "warning",
  success: "success",
  partial: "warning",
  failure: "danger",
  skipped: "neutral",
  cancelled: "neutral",
};

/** A run's status in words, in a tinted pill: by the title of its page. */
export function FlowStatusPill({ status }: { status: FlowStatus }) {
  return (
    <StatusPill tone={TONES[status]} className="text-sm">
      {FLOW_STATUS_WORDS[status]}
    </StatusPill>
  );
}
