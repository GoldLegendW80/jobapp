import type { Meta, StoryObj } from "@storybook/react-vite";
import { HttpResponse } from "msw";

import { AppAt } from "@/design-system/app-at";
import {
  EXPERIENCE,
  fakeProfileRun,
  profileRun,
  RUN_ID,
} from "@/design-system/fixtures/site-profile";
import { fakeSession, member } from "@/test/auth";

const meta = {
  title: "Pages/Applications/Site profile run",
  parameters: {
    layout: "fullscreen",
    page: true,
    docs: {
      description: {
        component:
          "The assistant completes the person's candidate profile on a career site, section by section: the sections to review first, where the run stands (its state in a pill, the sections done) in the rail. Nothing is saved on the site before the person approves the section. Route /site-profiles/:id, opened from the Account page.",
      },
    },
  },
  render: () => <AppAt path={`/site-profiles/${RUN_ID}`} />,
} satisfies Meta;

export default meta;
type Story = StoryObj<typeof meta>;

/** As a job seeker, I want to compare each field on the site with what the assistant would write, so that I approve only what I agree with. */
export const ReviewASectionBeforeSaving: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeProfileRun(profileRun("ready", { sections: [EXPERIENCE] }));
  },
};

const SECTIONS = [
  "Experience",
  "Education",
  "Skills",
  "Languages",
  "Preferences",
  "Documents",
];

/** As a job seeker, I want a site with many sections to fit my screen: the sections scroll in their own column, each section's Approve and Skip in view at its top, and where the run stands stays beside them. */
export const ManySections: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeProfileRun(
      profileRun("ready", {
        sections: SECTIONS.map((label, index) => ({
          ...EXPERIENCE,
          section: label.toLowerCase(),
          label,
          position: index + 1,
          values_hash: `hash-${label.toLowerCase()}-1`,
          screenshots: EXPERIENCE.screenshots.map((shot) => ({
            ...shot,
            id: `${shot.id}-${label.toLowerCase()}`,
            section: label.toLowerCase(),
          })),
        })),
      }),
    );
  },
};

/** As a job seeker, I want to see that the assistant is still filling, so that I wait instead of starting again. */
export const FollowTheFilling: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeProfileRun(profileRun("filling"));
  },
};

/** As a job seeker, I want to be told before a site that saves as I type is touched, so that I agree to only empty fields being filled. */
export const AgreeToASiteThatSavesAsYouType: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeProfileRun(
      profileRun("needs_person", { needs: "autosave_confirmation" }),
    );
  },
};

/** As a job seeker, I want to sign in to the site myself, so that the assistant never sees my password. */
export const SignInToTheSite: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeProfileRun(profileRun("needs_person", { needs: "signin" }));
  },
};

/** As a job seeker, I want to know in words why the work stopped, so that I know whether to start again. */
export const SeeWhyItStopped: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeProfileRun(profileRun("failed", { error_code: "fill_interrupted" }));
  },
};

/** As a job seeker, I want to see that my profile on the site is complete, so that I can move on. */
export const ProfileComplete: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeProfileRun(
      profileRun("done", {
        sections: [{ ...EXPERIENCE, state: "saved" }],
      }),
    );
  },
};

/** As a job seeker following an old link, I want to be told the request is gone, so that I go back to my Account page. */
export const RequestNoLongerExists: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeProfileRun(profileRun("ready"), () =>
      HttpResponse.json({ detail: "Not found." }, { status: 404 }),
    );
  },
};

/** As a job seeker, I want to retry when the completion of my profile could not be read, so that a server hiccup does not send me back to my Account page. */
export const CompletionUnavailable: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeProfileRun(profileRun("ready"), () =>
      HttpResponse.json({ detail: "Server error" }, { status: 500 }),
    );
  },
};

/** As a job seeker on my phone, I want to review a section field by field, so that I can approve it away from my desk. */
export const ReviewOnAPhone: Story = {
  globals: { viewport: { value: "mobile2", isRotated: false } },
  beforeEach: () => {
    fakeSession(member);
    fakeProfileRun(profileRun("ready", { sections: [EXPERIENCE] }));
  },
};
