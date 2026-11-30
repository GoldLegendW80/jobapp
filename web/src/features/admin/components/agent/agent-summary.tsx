import { Activity, Cpu, History, Wrench } from "lucide-react";

import { KeyFigure } from "@/components/blocks/key-figure";

import type { AgentPage } from "../../api/agents-api";
import { whenStarted } from "@/features/admin/helpers/agent-labels";

const capitalized = (word: string) =>
  word ? `${word.charAt(0).toUpperCase()}${word.slice(1)}` : word;

/**
 * The top of an agent's page, as its runs use it now (never the unsaved draft): the model, the
 * version, the newest run and the tools switched on.
 */
export function AgentSummary({ page }: { page: AgentPage }) {
  const last = page.runs[0];
  const on = page.tools.filter((tool) => tool.on).length;
  return (
    <section
      aria-label="This agent at a glance"
      className="grid grid-cols-2 gap-2 sm:gap-4 xl:grid-cols-4 [&_[data-slot=key-figure]>span]:text-2xl [&_[data-slot=key-figure]>span]:[overflow-wrap:anywhere]"
    >
      <KeyFigure label="Model" value={page.effective.model} icon={Cpu} />
      <KeyFigure
        label="Runs use"
        value={
          Object.keys(page.saved).length && page.version !== null
            ? `Version ${String(page.version)}`
            : "The code's"
        }
        icon={History}
      />
      <KeyFigure
        label="Last run"
        value={last ? capitalized(last.status) : "None yet"}
        icon={Activity}
        note={last ? whenStarted(last.started_at) : undefined}
      />
      <KeyFigure
        label="Tools"
        value={`${String(on)} of ${String(page.tools.length)}`}
        icon={Wrench}
        note="Switched on"
      />
    </section>
  );
}
