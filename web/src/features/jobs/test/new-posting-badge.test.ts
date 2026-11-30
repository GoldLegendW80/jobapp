import { describe, expect, it } from "vitest";

import { canChoose, isNewPosting } from "../helpers/jobs-list";

const NOW = new Date(2026, 10, 30, 23, 30);

describe("isNewPosting", () => {
  it("is New when still Found and found today or in the two days before", () => {
    expect(isNewPosting({ status: "found", found_on: "2026-11-30" }, NOW)).toBe(
      true,
    );
    expect(isNewPosting({ status: "found", found_on: "2026-11-28" }, NOW)).toBe(
      true,
    );
    expect(
      isNewPosting({ status: "found", found_on: "2026-11-28T22:00:00Z" }, NOW),
    ).toBe(true);
  });

  it("is not New once older, acted on, dated in the future or unreadable", () => {
    expect(isNewPosting({ status: "found", found_on: "2026-11-27" }, NOW)).toBe(
      false,
    );
    expect(
      isNewPosting({ status: "shortlisted", found_on: "2026-11-30" }, NOW),
    ).toBe(false);
    expect(isNewPosting({ status: "found", found_on: "2026-12-01" }, NOW)).toBe(
      false,
    );
    expect(isNewPosting({ status: "found", found_on: "soon" }, NOW)).toBe(
      false,
    );
  });
});

describe("canChoose", () => {
  it("offers Like and Pass only before anything was sent or decided", () => {
    expect(["found", "shortlisted", "cv_ready"].every(canChoose)).toBe(true);
    expect(
      ["staged", "applied", "interview", "rejected", "closed", "skipped"].some(
        canChoose,
      ),
    ).toBe(false);
  });
});
