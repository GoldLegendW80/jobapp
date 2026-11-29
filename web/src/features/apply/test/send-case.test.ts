import { describe, expect, it } from "vitest";

import {
  firstSentence,
  NOT_SENT_RETRY,
  NOT_SENT_STOP,
  nothingSent,
  sawLine,
  STILL_ASKS,
} from "../helpers/send-case";

const SEPARATOR = /[–—]| - /;
const unknown = (sendCase: string | null | undefined) => ({
  state: "submit_unknown",
  send_case: sendCase,
});

describe("what an application the app could not confirm says (A30)", () => {
  it.each([
    ["said_not_sent", true],
    ["waited_at_wall", true],
    ["may_have_sent", false],
    [null, false],
    [undefined, false],
    ["a_case_of_a_newer_api", false],
    ["Said_Not_Sent", false],
  ])("the server's case %s puts the one click first: %s", (sendCase, first) => {
    expect(nothingSent(unknown(sendCase))).toBe(first);
  });

  it("reads the case only on an application the app could not confirm", () => {
    expect(nothingSent({ state: "queued", send_case: "said_not_sent" })).toBe(
      false,
    );
    expect(nothingSent(null)).toBe(false);
    expect(sawLine({ state: "failed", send_case: "said_not_sent" })).toBeNull();
    expect(sawLine(unknown("may_have_sent"), "Nothing was sent.")).toBeNull();
  });

  it("says what the assistant saw in one sentence, with its own first sentence", () => {
    expect(
      sawLine(
        unknown("said_not_sent"),
        "The posting leads to a partner page.\nNo form there. I stopped.",
      ),
    ).toBe(
      "The assistant says it clicked no send button and sent nothing: “The posting leads to a partner page.”",
    );
    expect(sawLine(unknown("said_not_sent"), "   ")).toBe(
      "The assistant says it clicked no send button and sent nothing.",
    );
    expect(sawLine(unknown("said_not_sent"))).toBe(
      "The assistant says it clicked no send button and sent nothing.",
    );
    expect(sawLine(unknown("waited_at_wall"), "ignored")).toBe(
      "The assistant stopped at the site's sign in or account page to wait for you, and nobody came in time.",
    );
  });

  it("quotes a long report up to its bound, and a version number whole", () => {
    expect(firstSentence("Version 2.5 of the form failed. Then more.")).toBe(
      "Version 2.5 of the form failed.",
    );
    expect(firstSentence("No end mark at all")).toBe("No end mark at all");
    const long = firstSentence("x".repeat(1000)) ?? "";
    expect(long).toHaveLength(300);
    expect(long.endsWith("…")).toBe(true);
    expect(firstSentence(null)).toBeNull();
  });

  it("writes no dash as a separator", () => {
    for (const words of [
      STILL_ASKS,
      NOT_SENT_RETRY,
      NOT_SENT_STOP,
      sawLine(unknown("said_not_sent"), "Nothing was sent.") ?? "",
      sawLine(unknown("waited_at_wall")) ?? "",
    ])
      expect(words).not.toMatch(SEPARATOR);
  });
});
