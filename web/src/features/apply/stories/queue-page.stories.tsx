import type { Meta, StoryObj } from "@storybook/react-vite";
import { http, HttpResponse } from "msw";
import { userEvent, within } from "storybook/test";

import { AppAt } from "@/design-system/app-at";
import {
  application,
  fakeFormShots,
  FILLED,
  inMinutes,
  ONE_LEFT,
} from "@/design-system/fixtures/applications";
import {
  browserHolds,
  fakeLiveScreens,
  lease,
  liveRoutes,
} from "@/design-system/fixtures/live-browser";
import {
  cold,
  fakeFollowUps,
  followUp,
  waiting,
  written,
} from "@/design-system/fixtures/follow-ups";
import {
  AT_WORK_CHAT,
  chatWith,
  CODE_ASK,
  SIGNIN_ASK,
  WAIT_NOW,
} from "@/design-system/fixtures/agent-wait";
import { POSTINGS } from "@/design-system/fixtures/postings";
import type { Question } from "@/features/apply/api/apply-api";
import type { QueueItem } from "@/features/apply/api/queue-api";
import { fakeQueue } from "@/test/apply-queue";
import { fakeSession, member } from "@/test/auth";
import { makeDetail } from "@/test/jobs";
import { server } from "@/test/server";

const meta = {
  title: "Pages/Applications/Applications",
  parameters: {
    layout: "fullscreen",
    page: true,
    docs: {
      description: {
        component:
          "The person's applications, of a Like or of an Apply click, in three groups counted at the top and one tab each: what waits for them (each card says what happened, with its stage in a pill and its one action first), what is under way with its place in line, what ended; a fourth tab holds the follow ups. On a wide screen the page fits the window and the open tab scrolls under its title and actions. Route /applications. Nothing is submitted without the person: Approve, a Like in Full auto or the Apply click is that approval.",
      },
    },
  },
  render: () => <AppAt path="/applications" />,
} satisfies Meta;

export default meta;
type Story = StoryObj<typeof meta>;

const ready = () =>
  application(1, "ready", 0, {
    shot_id: "shot-1",
    left: 0,
    required_left: 0,
  });
const writing = () =>
  application(2, "queued", 1, {
    needs: "documents:writing",
    documents: {},
  });

/** The person's newest applications as the api lists them, ended ones among them, and their postings. */
function fakeRecent(items: QueueItem[]) {
  server.use(
    http.get("*/api/applications", () => HttpResponse.json({ items })),
    http.get("*/api/jobs/:id", ({ params }) => {
      const job = POSTINGS.find((one) => one.id === params.id);
      // Any other address (the searches, the sweeps) goes on to its own handler.
      if (!job) return undefined;
      return HttpResponse.json(makeDetail({ ...job }));
    }),
  );
}

/** What ended lately: one sent, one cancelled by the person, one whose posting closed. */
const endedLately = () => [
  application(5, "submitted", 4, { submitted_at: "2026-11-27T09:12:00Z" }),
  application(6, "cancelled", 5, {
    error_code: "cancelled_by_person",
    updated_at: "2026-11-26T16:40:00Z",
  }),
  application(7, "posting_closed", 6, { updated_at: "2026-11-24T08:05:00Z" }),
];

/** As a job seeker, I want what needs me, what is under way and what ended in three counted groups, so that I see at once where my applications stand. */
export const SeeWhereEveryApplicationStands: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeFormShots();
    const item = ready();
    const line = application(3, "queued", 2, {
      needs: "browser_line",
      place: 2,
    });
    fakeQueue([item, writing(), line], { [item.id]: FILLED });
    fakeRecent([item, writing(), line, ...endedLately()]);
  },
};

/** A busy month: 14 applications wait, 18 are under way, 40 ended, 3 follow ups. */
function fakeManyApplications() {
  const posting = (n: number) => n % POSTINGS.length;
  const waits = Array.from({ length: 14 }, (_, index) =>
    application(100 + index, "ready", posting(index), {
      shot_id: `shot-${index}`,
      left: 0,
      required_left: 0,
    }),
  );
  const going = Array.from({ length: 18 }, (_, index) =>
    application(200 + index, "queued", posting(index + 3), {
      needs: "browser_line",
      place: index + 1,
    }),
  );
  const ended = Array.from({ length: 40 }, (_, index) =>
    application(
      300 + index,
      index % 4 ? "submitted" : "cancelled",
      posting(index),
      {
        submitted_at: `2026-11-${String(27 - (index % 25)).padStart(2, "0")}T09:12:00Z`,
        updated_at: `2026-11-${String(27 - (index % 25)).padStart(2, "0")}T09:12:00Z`,
        ...(index % 4 ? {} : { error_code: "cancelled_by_person" }),
      },
    ),
  );
  const api = fakeQueue(
    [...waits, ...going],
    Object.fromEntries(waits.map((item) => [item.id, FILLED])),
  );
  fakeRecent([...waits, ...going, ...ended]);
  fakeFollowUps([followUp(), written(), waiting()]);
  return { api, waits };
}

/** As a job seeker with many applications, I want the page to fit my screen, each group in its own tab whose list scrolls under its title and actions, so that I never lose Approve all or Cancel all. */
export const ManyApplications: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeFormShots();
    fakeManyApplications();
  },
};

/** As a job seeker, I want the applications that ended in their own tab, ten at a time. */
export const ManyApplicationsEnded: Story = {
  ...ManyApplications,
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.click(await page.findByRole("tab", { name: /^Ended/ }));
  },
};

let manyApplications: ReturnType<typeof fakeManyApplications> | null = null;

/** As a job seeker, after Approve all ready on many forms, I want its results above the cards, so that I can still reach the ones it left out. */
export const ManyApplicationsApprovedAll: Story = {
  name: "Many applications, approved all",
  beforeEach: () => {
    fakeSession(member);
    fakeFormShots();
    manyApplications = fakeManyApplications();
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.click(
      await page.findByRole("button", { name: "Approve all ready (14)" }),
    );
    const dialog = within(
      await within(canvasElement.ownerDocument.body).findByRole("alertdialog"),
    );
    if (!manyApplications) return;
    const { api, waits } = manyApplications;
    // Every other form changes after the confirmation opened: those 7 are left out.
    waits.forEach((item, index) => {
      if (index % 2) api.versions[item.id] = 2;
    });
    await userEvent.click(
      dialog.getByRole("button", { name: "Approve and submit all" }),
    );
    await page.findByText("7 forms approved, 7 left out.");
  },
};

/** As a job seeker, I want to read the filled form and approve it in one click, so that it is sent with answers I checked. */
export const ApproveAReadyApplication: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeFormShots();
    const item = ready();
    fakeQueue([item, writing()], { [item.id]: FILLED });
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.click(
      await page.findByRole("button", { name: "Review the answers" }),
    );
  },
};

/** As a job seeker, I want the question the app could not answer opened and named, so that I answer it before anything is sent. */
export const AnswerWhatTheFormLeft: Story = {
  beforeEach: () => {
    fakeSession(member);
    const item = application(1, "ready", 0, { left: 1, required_left: 1 });
    fakeQueue([item], { [item.id]: ONE_LEFT });
  },
};

/** As a job seeker, I want to approve every complete form at once, so that a morning of Likes takes one confirmation. */
export const ApproveAllReady: Story = {
  beforeEach: () => {
    fakeSession(member);
    const items = [
      application(1, "ready", 0),
      application(2, "ready", 1),
      application(3, "ready", 3),
    ];
    fakeQueue(
      items,
      Object.fromEntries(items.map((item) => [item.id, FILLED])),
    );
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.click(
      await page.findByRole("button", { name: /Approve all ready/ }),
    );
  },
};

/** As a job seeker, I want to see what is being written, filled and sent, so that I know nothing is stuck. */
export const FollowApplicationsUnderWay: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeQueue([
      writing(),
      application(3, "filling", 2, { mode: "direct" }),
      application(4, "approved", 3),
    ]);
  },
};

/** As a job seeker, I want each card to say my other application to the same company, so that I know when one job found on two boards goes out twice. */
export const SeeTwoApplicationsToOneCompany: Story = {
  beforeEach: () => {
    fakeSession(member);
    const first = application(3, "filling", 2, { mode: "direct" });
    const second = application(4, "queued", 3, {
      mode: "direct",
      company: `${first.company} SA`,
    });
    fakeQueue([
      {
        ...first,
        same_company: [
          `You also apply to ${second.company} with ${second.title}.`,
        ],
      },
      {
        ...second,
        same_company: [
          `You also apply to ${first.company} with ${first.title}.`,
        ],
      },
    ]);
  },
};

/** As a job seeker, I want to stop every application under way in one click, told first which ones may already have been sent, so that nothing more goes out when I change my mind. */
export const CancelAllUnderWay: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeQueue([
      writing(),
      application(3, "filling", 2, { mode: "direct" }),
      application(4, "submitting", 3, { mode: "direct" }),
    ]);
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.click(
      await page.findByRole("button", { name: /Cancel all/ }),
    );
  },
};

/** As a job seeker, I want to stop an application the assistant is sending, told that the site may already have it, so that I know to check before I apply again. */
export const StopAfterASendButton: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeQueue([
      application(4, "submit_unknown", 3, {
        mode: "direct",
        error_code: "cancelled_by_person",
      }),
    ]);
  },
};

/** As a job seeker who clicked Apply, I want the card of an application the assistant sends by itself to list its documents without asking me to review them, so that my click stays the only approval it needs. */
export const DocumentsOfAnApplicationSentByItself: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeQueue([
      application(3, "filling", 2, {
        mode: "direct",
        documents: {
          cv: { number: 2, fit: "one_page", corrections: 0 },
          letter: { number: 2, fit: "one_page", corrections: 2 },
        },
      }),
    ]);
  },
};

/** As a job seeker, I want to watch the assistant fill and send my applications in my browser, so that I see what it does and can take over. */
export const WatchApplicationsInTheBrowser: Story = {
  beforeEach: () => {
    fakeSession(member);
    liveRoutes();
    const filling = application(3, "filling", 2, { mode: "direct" });
    browserHolds(
      lease({
        purpose: "apply_agent",
        application_id: filling.id,
        max_s: 3600,
      }),
    );
    fakeQueue([filling, application(4, "approved", 3)]);
    return fakeLiveScreens({ pages: ["form"] });
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.click(
      await page.findByRole("button", { name: "Watch the browser" }),
    );
  },
};

/**
 * The apply agent waits for the person on `ask` (A25): its card, the detail with the chat, and its
 * lease waiting in the browser (`wait`: browserd's reason, `takeover` once the person has it).
 */
function assistantWaits(
  ask: Question,
  { wait = "ask_person", state = "needs_person" } = {},
) {
  fakeSession(member);
  liveRoutes();
  const item = application(3, state, 2, {
    mode: "direct",
    needs: "agent_waits",
  });
  browserHolds(
    lease({
      purpose: "apply_agent",
      application_id: item.id,
      state: "waiting_person",
      wait_reason: wait,
      wait_host: ask.host,
      wait_minutes_left: 11,
      max_s: 3600,
    }),
  );
  const queue = fakeQueue([item]);
  queue.now = WAIT_NOW;
  queue.details[item.id] = { question: ask, chat: chatWith(ask), agent: true };
  return fakeLiveScreens({ pages: ["form"] });
}

const watch = async ({ canvasElement }: { canvasElement: HTMLElement }) => {
  await userEvent.click(
    await within(canvasElement).findByRole("button", {
      name: "Watch the browser",
    }),
  );
};

/** As a job seeker, I want to read what the assistant asks me in its own words, answer it here or use the browser, so that the application goes on without starting again. */
export const AnswerTheAssistant: Story = {
  beforeEach: () => assistantWaits(SIGNIN_ASK),
};

/** As a job seeker, I want to give the code the site sent me in the app, so that the app types it on the site and the assistant never sees it. */
export const GiveACodeInTheApp: Story = {
  beforeEach: () => assistantWaits(CODE_ASK),
};

/** As a job seeker, I want to type a code the site sent me in the browser myself, so that the assistant goes on from the same page. */
export const TypeACodeInTheBrowser: Story = {
  beforeEach: () => assistantWaits(CODE_ASK),
  play: watch,
};

/** As a job seeker, I want to write to the assistant while it fills my application and see whether it read my message, so that it knows what I want without waiting for a question. */
export const WriteToTheAssistant: Story = {
  beforeEach: () => {
    fakeSession(member);
    const item = application(3, "filling", 2, { mode: "direct" });
    const queue = fakeQueue([item]);
    queue.now = WAIT_NOW;
    queue.details[item.id] = { chat: AT_WORK_CHAT, agent: true };
  },
};

/** As a job seeker, I want to know why the assistant stopped when a page showed my code again, so that I check the site, then finish in the browser or apply again. */
export const TheCodeShowedAgain: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeQueue([
      application(3, "submit_unknown", 2, {
        mode: "direct",
        error_code: "code_shown",
      }),
    ]);
  },
};

/** As a job seeker, I want to know that the browser is mine until I give it back and for how long, so that I finish what the site asks in time. */
export const UseTheBrowserDuringAWait: Story = {
  beforeEach: () => assistantWaits(SIGNIN_ASK, { wait: "takeover" }),
  play: watch,
};

/** As a job seeker, I want to be told when a send button was clicked before the assistant asked, so that I check the site before anything else. */
export const AnAskAfterASendButton: Story = {
  beforeEach: () =>
    assistantWaits(
      { ...SIGNIN_ASK, after_send: true },
      { state: "submitting" },
    ),
};

/** As a job seeker who did not come in time, I want to read what the assistant asked and try again when I am ready, so that nothing is lost. */
export const TheAssistantStoppedWaiting: Story = {
  beforeEach: () => {
    fakeSession(member);
    const item = application(3, "needs_person", 2, {
      mode: "direct",
      needs: "agent_asked",
    });
    const queue = fakeQueue([item]);
    queue.details[item.id] = {
      question: { ...SIGNIN_ASK, live: false },
      chat: chatWith(SIGNIN_ASK, "person_late"),
    };
  },
};

/** As a job seeker who did not come to a sign in after a send button, I want Resume first and It was sent beside it, so that I go on without sending twice. */
export const NobodyCameToASignInAfterASendButton: Story = {
  beforeEach: () => {
    fakeSession(member);
    const item = application(5, "submit_unknown", 2, {
      mode: "direct",
      error_code: "person_late",
      send_case: "may_have_sent",
      send_case_arm: 27,
    });
    const queue = fakeQueue([item]);
    queue.details[item.id] = {
      agent: true,
      question: { ...SIGNIN_ASK, live: false, after_send: true },
      chat: chatWith(SIGNIN_ASK, "person_late"),
    };
  },
};

/** As a job seeker, I want each send the app could not confirm to say what the assistant saw, with one click to try again when it says nothing was sent, so that I answer what really happened without a needless step. */
export const WhatTheAssistantSaidOfTheSend: Story = {
  beforeEach: () => {
    fakeSession(member);
    const said = application(4, "submit_unknown", 2, {
      mode: "direct",
      error_code: "no_confirmation",
      send_case: "said_not_sent",
      send_case_arm: 41,
    });
    const queue = fakeQueue([
      application(1, "submit_unknown", 3, {
        mode: "direct",
        error_code: "send_clicked",
        send_case: "may_have_sent",
        send_case_arm: 12,
      }),
      application(2, "submit_unknown", 1, {
        mode: "direct",
        error_code: "person_late",
        send_case: "waited_at_wall",
        send_case_arm: 27,
      }),
      said,
    ]);
    queue.details[said.id] = {
      summary:
        "The posting leads to a partner page with no form to apply. Nothing was typed.",
    };
  },
};

/** As a job seeker, when the app could not fill an offer's form and nothing is in it, I want "Let the assistant apply", so that the assistant finds the form itself, asks me to sign in and shows me the list to confirm. */
export const LetTheAssistantApply: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeQueue([
      application(1, "needs_person", 2, {
        mode: "review",
        needs: "submit_not_designated",
        offers_assistant: true,
      }),
    ]);
  },
};

/** As a job seeker, I want to say whether an application went through when the app could not tell, so that it is never sent twice. */
export const ConfirmWhatTheAppCouldNotSee: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeQueue([application(1, "submit_unknown", 2)]);
  },
};

/** What did not go through lately: two failed, one a guardrail stopped, one the person cancelled, beside one sent. */
const failedLately = () => [
  application(11, "failed", 0, {
    mode: "direct",
    error_code: "agent_failed",
    updated_at: "2026-12-06T10:20:00Z",
  }),
  application(12, "failed", 1, {
    mode: "direct",
    error_code: "anthropic_busy",
    updated_at: "2026-12-06T09:02:00Z",
  }),
  application(13, "blocked", 2, {
    error_code: "documents_not_written",
    updated_at: "2026-12-05T17:45:00Z",
  }),
  application(14, "cancelled", 3, {
    error_code: "cancelled_by_person",
    updated_at: "2026-12-05T08:30:00Z",
  }),
  application(15, "submitted", 4, { submitted_at: "2026-12-04T15:00:00Z" }),
];
const mayHaveBeenSent = () =>
  application(16, "submit_unknown", 5, { mode: "direct" });

/** As a job seeker, I want to see only what failed and select it all at once, so that relaunching a bad morning takes one click. */
export const SelectWhatFailedToRelaunch: Story = {
  beforeEach: () => {
    fakeSession(member);
    const unknown = mayHaveBeenSent();
    fakeQueue([unknown]);
    fakeRecent([unknown, ...failedLately()]);
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.click(await page.findByRole("radio", { name: /Failed/ }));
    await userEvent.click(
      await page.findByRole("button", { name: /Select all/ }),
    );
  },
};

/** As a job seeker, I want one confirmation that lists every application I relaunch, how its end reads and how the new ones apply, so that nothing starts that I did not see. */
export const ConfirmARelaunchOfMixedStates: Story = {
  beforeEach: () => {
    fakeSession(member);
    const unknown = mayHaveBeenSent();
    fakeQueue([unknown]);
    fakeRecent([unknown, ...failedLately()]);
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.click(
      await page.findByRole("button", { name: /Select all/ }),
    );
    await userEvent.click(
      await page.findByRole("checkbox", {
        name: /to relaunch/,
        checked: false,
      }),
    );
    await userEvent.click(
      await page.findByRole("button", { name: /Relaunch 5 applications/ }),
    );
  },
};

/** As a job seeker, I want to know why the site refused a form and what I can do, so that I can fix it and try again. */
export const FixWhatTheSiteRefused: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeFormShots();
    fakeQueue([
      application(1, "refused_by_site", 3, {
        shot_id: "shot-1",
        reason: {
          code: "site_errors",
          sentence:
            "The site said the notice period must be a number of weeks, so nothing was sent.",
        },
      }),
    ]);
  },
};

/** As a job seeker in Full auto, I want to see what was sent today and cancel one still on hold, so that my Like stays my decision. */
export const CancelDuringTheFullAutoHold: Story = {
  beforeEach: () => {
    fakeSession(member);
    const api = fakeQueue([
      application(1, "held", 1, {
        mode: "full_auto",
        hold_until: inMinutes(12),
      }),
      application(2, "ready", 4, {
        mode: "review",
        reason: {
          code: "below_min_fit",
          sentence:
            "This posting's fit is below your threshold for Full auto, so it waits for you.",
        },
      }),
    ]);
    api.mode = "full_auto";
    api.now = new Date().toISOString();
    api.summary = {
      since: new Date().toISOString().slice(0, 10) + "T00:00:00Z",
      submitted: 3,
      held: 1,
      sent_to_review: [
        {
          code: "below_min_fit",
          sentence:
            "This posting's fit is below your threshold for Full auto, so it waits for you.",
          count: 1,
        },
      ],
    };
  },
};

/** As a job seeker with nothing in progress, I want the page to say where applications come from, so that I know what to do next. */
export const NothingInTheQueue: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeQueue([]);
  },
};

/** As a job seeker, I want to know when the queue could not be read, so that I try again instead of thinking it is empty. */
export const QueueUnavailable: Story = {
  beforeEach: () => {
    fakeSession(member);
    server.use(
      http.get("*/api/apply/queue", () =>
        HttpResponse.json({ detail: "Server error" }, { status: 500 }),
      ),
      http.get("*/api/apply/summary", () =>
        HttpResponse.json({
          since: "2026-11-06T00:00:00Z",
          submitted: 0,
          held: 0,
          sent_to_review: [],
        }),
      ),
    );
  },
};

/** As a job seeker on my phone, I want to approve and follow my applications, so that I can act between two things. */
export const ApplicationsOnAPhone: Story = {
  globals: { viewport: { value: "mobile2", isRotated: false } },
  beforeEach: () => {
    fakeSession(member);
    fakeFormShots();
    const item = ready();
    fakeQueue([item, writing()], { [item.id]: FILLED });
  },
};

/** As a job seeker, I want to see which applications wait for a follow up and have a draft written on my click, so that I send it myself and the next date moves. */
export const FollowUpADueApplication: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeQueue([]);
    fakeFollowUps([followUp(), waiting(), cold()]);
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    const [first] = await page.findAllByRole("button", {
      name: "Write a draft",
    });
    if (first) await userEvent.click(first);
  },
};

/** As a job seeker, I want the draft in my words before I send it from my own mail, then to say I sent it. */
export const SendAFollowUpFromMyMail: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeQueue([]);
    fakeFollowUps([written()]);
  },
};

/** As a job seeker, I want to turn follow ups off, so that the app reminds me of nothing. */
export const FollowUpsOff: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeQueue([]);
    fakeFollowUps([followUp()], false);
  },
};
