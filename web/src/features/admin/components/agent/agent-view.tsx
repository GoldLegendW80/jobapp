import { Page, PageBody } from "@/components/blocks/page";
import { Part, Parts } from "@/components/blocks/parts";
import { PageHeader } from "@/components/blocks/page-header";

import type { AgentPage } from "../../api/agents-api";
import { useAgentDraft } from "@/features/admin/api/use-agent-draft";
import { AGENT_TRAIL } from "@/features/admin/helpers/agent-labels";
import { AgentSummary } from "./agent-summary";
import { ClaudeCodeSection } from "./claude-code-section";
import { CodeChangedNotice } from "./code-changed-notice";
import { FirstMessageSection } from "./first-message-section";
import { IdentitySection } from "./identity-section";
import { ModelSection } from "./model-section";
import { ParametersSection } from "./parameters-section";
import { RecentRunsSection } from "./recent-runs-section";
import { RevertDialog } from "./revert-dialog";
import { SaveSection } from "./save-section";
import { SystemPromptSection } from "./system-prompt-section";
import { ToolsSection } from "./tools-section";
import { VersionHistorySection } from "./version-history-section";

const PARTS = [
  {
    id: "glance",
    label: "At a glance",
    description: "How it runs now: model, version, last run, tools.",
  },
  {
    id: "edit",
    label: "Description and model",
    description: "What it is for, its model, effort and limits.",
  },
  {
    id: "prompt",
    label: "System prompt",
    description: "Its instructions, and how they differ from the code's.",
  },
  {
    id: "message",
    label: "First message",
    description: "The message a run starts from.",
  },
  { id: "tools", label: "Tools", description: "The tools it may call." },
  {
    id: "save",
    label: "Save",
    description: "Your changes as a new version.",
  },
  { id: "runs", label: "Recent runs", description: "Its last runs." },
  {
    id: "input",
    label: "Input and Claude Code",
    description: "What a run takes, and how Claude Code runs it.",
  },
  { id: "versions", label: "Versions", description: "Every saved version." },
] as const;

/**
 * One agent: what the code changed, then its parts, one at a time beside their list: how it runs
 * at a glance, the editable ones as a draft and their save, then what is read only (its
 * runs, its input, how Claude Code runs it, versions).
 */
export function AgentView({ page }: { page: AgentPage }) {
  const agent = useAgentDraft(page);
  const fields = {
    page,
    draft: agent.draft,
    problems: agent.problems,
    onEdit: agent.edit,
  };

  return (
    <Page fill>
      <PageHeader
        trail={AGENT_TRAIL}
        title={page.name}
        description={page.effective.description}
      />
      <PageBody fill>
        {page.code_changed.length ? (
          <CodeChangedNotice
            page={page}
            onRevert={agent.askRevert}
            busy={agent.saving}
          />
        ) : null}
        <Parts label="Agent parts" parts={PARTS}>
          <Part id="glance">
            <AgentSummary page={page} />
          </Part>
          <Part id="edit">
            <IdentitySection {...fields} />
            <ModelSection {...fields} />
          </Part>
          <Part id="prompt">
            <SystemPromptSection {...fields} />
          </Part>
          <Part id="message">
            <FirstMessageSection {...fields} />
          </Part>
          <Part id="tools">
            <ToolsSection {...fields} />
          </Part>
          <Part id="save">
            <SaveSection page={page} agent={agent} />
          </Part>
          <Part id="runs">
            <RecentRunsSection page={page} />
          </Part>
          <Part id="input">
            <ParametersSection page={page} />
            <ClaudeCodeSection page={page} />
          </Part>
          <Part id="versions">
            <VersionHistorySection page={page} />
          </Part>
        </Parts>
      </PageBody>

      <RevertDialog
        name={page.name}
        open={agent.reverting}
        error={agent.error}
        busy={agent.saving}
        onCancel={agent.cancelRevert}
        onRevert={agent.revert}
      />
    </Page>
  );
}
