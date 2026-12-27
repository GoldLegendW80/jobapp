import {
  BookOpen,
  CircleHelp,
  MessageSquareText,
  MessagesSquare,
  TriangleAlert,
} from "lucide-react";
import { useParams } from "react-router";

import { EmptyState } from "@/components/blocks/empty-state";
import { KeyFigure } from "@/components/blocks/key-figure";
import { LoadError } from "@/components/blocks/load-error";
import { LoadingCard } from "@/components/blocks/loading-card";
import { NotFoundPage } from "@/components/blocks/not-found-page";
import { Page, PageBody } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { PrepareButton } from "@/components/shared/documents/interview-prep/prepare-button";
import { useJob } from "@/features/jobs/api/use-job";
import { useTitle } from "@/hooks/use-title";
import { isApiError } from "@/lib/api";

import type { PrepContent } from "../api/interview-prep-api";
import { useInterviewPrep } from "../api/use-interview-prep";
import { PrepDebrief } from "../components/interview-prep/prep-debrief";
import { PrepPractice } from "../components/interview-prep/prep-practice";
import {
  PrepAsk,
  PrepGaps,
  PrepQuestions,
} from "../components/interview-prep/prep-questions";
import { PrepStories } from "../components/interview-prep/prep-stories";

/**
 * /jobs/:id/interview: the interview preparation of a posting. How many questions, gaps, stories
 * and questions to ask it holds, then each of them (the stories kept for the profile on accept)
 * and the Debrief in the main column; Practice opens the side rail, and comes first on a phone.
 * Prepare again rewrites it and keeps the Debrief.
 */
export function InterviewPrepPage() {
  const { id = "" } = useParams();
  const job = useJob(id);
  const prep = useInterviewPrep(id);
  useTitle(
    job.data
      ? `Interview preparation for ${job.data.title} at ${job.data.company}`
      : "Interview preparation",
  );
  const missing = (error: unknown) => isApiError(error) && error.status === 404;
  if (missing(job.error) || missing(prep.error)) return <NotFoundPage />;

  const trail = [
    { to: "/jobs", label: "Jobs" },
    { to: `/jobs/${id}`, label: job.data?.title ?? "Posting" },
  ];
  const document = prep.data?.document ?? null;
  const writing = prep.data?.writing?.status;
  const written = document !== null && document.versions > 0;
  return (
    <Page fill>
      <PageHeader
        trail={trail}
        title="Interview preparation"
        description={
          job.data
            ? `${job.data.title} at ${job.data.company}. What they may ask, what to answer, and a practice one question at a time.`
            : undefined
        }
        actions={
          written && writing !== "running" ? (
            <PrepareButton jobId={id} label="Prepare again" variant="outline" />
          ) : null
        }
      />
      {prep.isPending ? (
        <LoadingCard>Loading the interview preparation</LoadingCard>
      ) : prep.isError ? (
        <LoadError query={prep}>
          The interview preparation could not be loaded.
        </LoadError>
      ) : !written && writing === "running" ? (
        <LoadingCard>
          Preparing your interview. This takes about a minute.
        </LoadingCard>
      ) : !written ? (
        <EmptyState
          icon={MessageSquareText}
          title={
            writing === "failed"
              ? "The preparation could not be written"
              : "Not prepared yet"
          }
          description="Get the questions to expect, your gaps, stories with your own figures and questions to ask. Nothing is searched on the web."
          actions={
            <PrepareButton jobId={id} label="Prepare for the interview" />
          }
        />
      ) : (
        <PageBody
          fill
          lead={
            <PrepPractice
              jobId={id}
              documentId={document.id}
              messages={prep.data.practice}
              answering={prep.data.practice_open}
            />
          }
        >
          {writing === "running" ? (
            <LoadingCard>
              Preparing again. This takes about a minute.
            </LoadingCard>
          ) : null}
          <PrepAtAGlance content={document.draft} />
          <PrepQuestions content={document.draft} />
          <PrepGaps content={document.draft} />
          <PrepStories
            jobId={id}
            prep={{ ...document, proposal: prep.data.stories_proposal }}
          />
          <PrepAsk content={document.draft} />
          <PrepDebrief jobId={id} entries={document.draft.debrief} />
        </PageBody>
      )}
    </Page>
  );
}

/** The size of each part of the preparation, before the parts themselves. */
function PrepAtAGlance({ content }: { content: PrepContent }) {
  return (
    <section
      aria-label="Your preparation at a glance"
      className="grid grid-cols-2 gap-2 sm:gap-4 lg:grid-cols-4"
    >
      <KeyFigure
        label="Questions to expect"
        value={content.expected.length}
        icon={MessagesSquare}
      />
      <KeyFigure
        label="Gaps to answer"
        value={content.gaps.length}
        icon={TriangleAlert}
      />
      <KeyFigure
        label="Your stories"
        value={content.stories.length}
        icon={BookOpen}
      />
      <KeyFigure
        label="Questions to ask"
        value={content.ask.length}
        icon={CircleHelp}
      />
    </section>
  );
}
