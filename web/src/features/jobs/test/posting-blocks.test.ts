import { describe, expect, it } from "vitest";

import {
  headingOf,
  inlineParts,
  postingBlocks,
  type PostingBlock,
} from "../helpers/posting-blocks";

/** Every word a block shows, in order: what the person reads. */
function wordsOf(blocks: PostingBlock[]): string[] {
  return blocks.flatMap((block) => {
    if (block.kind === "rule") return [];
    if (block.kind === "list")
      return block.items.flatMap((item) =>
        [item.marker ?? "", item.text].join(" ").split(/\s+/).filter(Boolean),
      );
    return block.text.split(/\s+/).filter(Boolean);
  });
}

describe("headingOf", () => {
  it.each([
    ["Requirements", "Requirements"],
    ["Responsibilities:", "Responsibilities:"],
    ["Responsabilités", "Responsabilités"],
    ["About you", "About you"],
    ["About the role", "About the role"],
    ["What you'll do", "What you'll do"],
    ["What you’ll do", "What you’ll do"],
    ["Profil recherché", "Profil recherché"],
    ["Profil recherché :", "Profil recherché :"],
    ["Vos missions", "Vos missions"],
    ["Ce que nous offrons", "Ce que nous offrons"],
    ["À propos", "À propos"],
    ["Qui sommes-nous ?", "Qui sommes-nous ?"],
    ["Your tasks at Example Robotics:", "Your tasks at Example Robotics:"],
    ["Ce que tu feras chez nous :", "Ce que tu feras chez nous :"],
    ["## The team", "The team"],
    ["### Stack ###", "Stack"],
    ["**Benefits**", "Benefits"],
    ["**Nice to have:**", "Nice to have:"],
    ["**Le poste**:", "Le poste:"],
    ["__Perks__", "Perks"],
    ["PROFIL RECHERCHÉ", "PROFIL RECHERCHÉ"],
    ["YOUR MISSION", "YOUR MISSION"],
    ["requirements", "requirements"],
  ])("reads %j as a heading", (line, heading) => {
    expect(headingOf(line)).toBe(heading);
  });

  it.each([
    "Location: Paris",
    "Salary: 50k to 60k EUR",
    "Lieu : Lyon",
    "We build robots that paint walls for example cities.",
    "Requirements include five years of Python and a taste for robots.",
    "Requirements.",
    "See https://careers.example.org/jobs: apply there",
    "CDI",
    "SQL, AWS, GCP",
    "PYTHON, SQL",
    "NOTE.",
    "a".repeat(81) + ":",
    "#hashtag",
    "#",
    "**bold** and more words",
    "Python",
    "Paris",
    "Remote friendly",
    "",
    "   ",
    "::",
    "Join us!",
    "Who are you?",
  ])("leaves %j as it is", (line) => {
    expect(headingOf(line)).toBeNull();
  });
});

describe("postingBlocks", () => {
  it("reads headings, bullet lists and paragraphs", () => {
    const text = [
      "Example Robotics builds painting robots.",
      "",
      "Requirements:",
      "- Five years of Python",
      "* Some SQL",
      "• A taste for robots",
      "",
      "Nice to have",
      "1. Rust",
      "2) Kubernetes",
      "",
      "We answer within a week.",
    ].join("\n");
    expect(postingBlocks(text)).toEqual([
      { kind: "paragraph", text: "Example Robotics builds painting robots." },
      { kind: "heading", text: "Requirements:" },
      {
        kind: "list",
        ordered: false,
        items: [
          { marker: null, text: "Five years of Python" },
          { marker: null, text: "Some SQL" },
          { marker: null, text: "A taste for robots" },
        ],
      },
      { kind: "heading", text: "Nice to have" },
      {
        kind: "list",
        ordered: true,
        items: [
          { marker: "1.", text: "Rust" },
          { marker: "2)", text: "Kubernetes" },
        ],
      },
      { kind: "paragraph", text: "We answer within a week." },
    ]);
  });

  it("keeps a paragraph's single line breaks when blank lines part the paragraphs", () => {
    expect(
      postingBlocks("First paragraph.\n\nSecond paragraph\nwith a line break."),
    ).toEqual([
      { kind: "paragraph", text: "First paragraph." },
      { kind: "paragraph", text: "Second paragraph\nwith a line break." },
    ]);
  });

  it("makes each line a paragraph in a text of one line per block, a title put first", () => {
    const text = [
      "Robot Painter",
      "",
      "Example Robotics builds painting robots.",
      "Vos missions",
      "Peindre des murs avec nos robots.",
      "Former les équipes sur site.",
      "Profil recherché",
      "Trois ans d'expérience en robotique.",
      "Un permis B.",
    ].join("\n");
    expect(postingBlocks(text).map((block) => block.kind)).toEqual([
      "paragraph",
      "paragraph",
      "heading",
      "paragraph",
      "paragraph",
      "heading",
      "paragraph",
      "paragraph",
    ]);
  });

  it("keeps a flat text of one line as one paragraph, whole", () => {
    const flat =
      "We build example robots. You will paint walls with them. Requirements: five years of Python, some SQL. We offer a team of ten in Lyon.";
    expect(postingBlocks(flat)).toEqual([{ kind: "paragraph", text: flat }]);
  });

  it("splits a line of inline bullets into its lead and a list", () => {
    expect(
      postingBlocks("Stack: • Python • SQL • Docker\nWe answer within a week."),
    ).toEqual([
      { kind: "heading", text: "Stack:" },
      {
        kind: "list",
        ordered: false,
        items: [
          { marker: null, text: "Python" },
          { marker: null, text: "SQL" },
          { marker: null, text: "Docker" },
        ],
      },
      { kind: "paragraph", text: "We answer within a week." },
    ]);
  });

  it("does not split on one inline bullet or on hyphens", () => {
    expect(postingBlocks("Paris • Remote")).toEqual([
      { kind: "paragraph", text: "Paris • Remote" },
    ]);
    expect(postingBlocks("A full-stack role - Lyon - CDI")).toEqual([
      { kind: "paragraph", text: "A full-stack role - Lyon - CDI" },
    ]);
  });

  it.each([
    "-5% churn this year",
    "*Note: remote only",
    "**Python** for five years",
    "2024. A year of growth",
    "1.5 years of Go",
    "•Python",
  ])("leaves %j out of any list", (line) => {
    expect(postingBlocks(line)[0]!.kind).not.toBe("list");
  });

  it("reads a short line above a list as its heading", () => {
    expect(
      postingBlocks("Nice to have\n- Rust\n\nWe use\n- Python").map((block) =>
        block.kind === "heading" ? block.text : block.kind,
      ),
    ).toEqual(["Nice to have", "list", "We use", "list"]);
  });

  it.each([
    "We answer within a week.\n- Rust",
    "First, a call; then\n- Rust",
    "Intro.\n\nTwo lines of text\nthat run on\n- Rust",
    "x".repeat(61) + "\n- Rust",
    "We use\n\n- Rust",
  ])("leaves the line above a list a paragraph in %j", (text) => {
    expect(postingBlocks(text).some((block) => block.kind === "heading")).toBe(
      false,
    );
  });

  it("reads a separator line as a rule", () => {
    expect(postingBlocks("One.\n\n---\n\nTwo.")).toEqual([
      { kind: "paragraph", text: "One." },
      { kind: "rule" },
      { kind: "paragraph", text: "Two." },
    ]);
  });

  it("leaves HTML and entities as text", () => {
    const text = "<script>alert(1)</script>\n\n&amp; <b>bold?</b>";
    expect(postingBlocks(text)).toEqual([
      { kind: "paragraph", text: "<script>alert(1)</script>" },
      { kind: "paragraph", text: "&amp; <b>bold?</b>" },
    ]);
  });

  it("returns nothing for a blank text, and reads Windows line ends", () => {
    expect(postingBlocks("  \n\n \n")).toEqual([]);
    expect(postingBlocks("Missions\r\n- Paint\r\n- Fix")).toEqual([
      { kind: "heading", text: "Missions" },
      {
        kind: "list",
        ordered: false,
        items: [
          { marker: null, text: "Paint" },
          { marker: null, text: "Fix" },
        ],
      },
    ]);
  });

  it("never drops nor changes a word of a long posting", () => {
    const section = [
      "## Section",
      "Intro line with **bold** words, a [link](https://example.org/a) and <tags>.",
      "- item one",
      "- item two",
      "3. numbered",
      "Profil :",
      "Stack: • a • b",
      "",
    ].join("\n");
    const text = section.repeat(2000);
    expect(text.length).toBeGreaterThan(150_000);
    const blocks = postingBlocks(text);
    const shown = wordsOf(blocks).join(" ");
    const written = text
      .replace(/^## /gm, "")
      .replace(/^- /gm, "")
      .replace(/ •/g, "")
      .split(/\s+/)
      .filter(Boolean)
      .join(" ");
    expect(shown).toBe(written);
  });
});

describe("inlineParts", () => {
  it("reads markdown bold", () => {
    expect(inlineParts("Use **Python** and __SQL__ daily")).toEqual([
      { kind: "text", text: "Use " },
      { kind: "strong", text: "Python" },
      { kind: "text", text: " and " },
      { kind: "strong", text: "SQL" },
      { kind: "text", text: " daily" },
    ]);
  });

  it("leaves a lone or empty marker as written", () => {
    expect(inlineParts("5 ** 2 and ****")).toEqual([
      { kind: "text", text: "5 ** 2 and ****" },
    ]);
    expect(inlineParts("snake__case_name")).toEqual([
      { kind: "text", text: "snake__case_name" },
    ]);
  });

  it("shows a markdown link as its words and its address, as text", () => {
    expect(inlineParts("[Apply here](https://jobs.example.org/1)")).toEqual([
      { kind: "text", text: "Apply here (https://jobs.example.org/1)" },
    ]);
    expect(inlineParts("[click](javascript:alert(1))")).toEqual([
      { kind: "text", text: "[click](javascript:alert(1))" },
    ]);
  });
});

describe("postingBlocks on long runs", () => {
  // Measured: each runs in a few milliseconds once linear; quadratic, the first took about 10 s.
  const BOUND_MS = 1500;
  const timed = <T>(read: () => T): T => {
    const start = performance.now();
    const result = read();
    expect(performance.now() - start).toBeLessThan(BOUND_MS);
    return result;
  };

  it.each<[string, string, PostingBlock[]]>([
    [
      "spaces before an inline bullet",
      "a" + " ".repeat(100_000) + "•x",
      [{ kind: "paragraph", text: "a •x" }],
    ],
    [
      "tabs and spaces before an inline bullet",
      "a" + "\t ".repeat(50_000) + "•x",
      [{ kind: "paragraph", text: "a •x" }],
    ],
    [
      "spaces inside a markdown heading",
      "# a" + " ".repeat(100_000) + "x",
      [{ kind: "heading", text: "a x" }],
    ],
    [
      "tabs inside a markdown heading",
      "# a" + "\t".repeat(100_000) + "x",
      [{ kind: "heading", text: "a x" }],
    ],
    [
      "hashes and spaces mixed in a markdown heading",
      "# a" + " #".repeat(50_000),
      [{ kind: "heading", text: "a" + " #".repeat(49_999) }],
    ],
    [
      "a run of hashes in a markdown heading",
      "# " + "#".repeat(100_000) + "x",
      [{ kind: "heading", text: "#".repeat(100_000) + "x" }],
    ],
    [
      "a run of hashes alone",
      "#".repeat(100_000),
      [{ kind: "paragraph", text: "#".repeat(100_000) }],
    ],
    [
      "a run of bullets",
      "• ".repeat(50_000) + "x",
      [
        {
          kind: "list",
          ordered: false,
          items: [{ marker: null, text: "• ".repeat(49_999) + "x" }],
        },
      ],
    ],
    [
      "dashes spaced like a rule, then a word",
      "- ".repeat(50_000) + "x",
      [
        {
          kind: "list",
          ordered: false,
          items: [{ marker: null, text: "- ".repeat(49_999) + "x" }],
        },
      ],
    ],
    ["a rule of tabs and dashes", "-\t".repeat(50_000), [{ kind: "rule" }]],
  ])("reads %s in linear time", (_name, text, blocks) => {
    expect(timed(() => postingBlocks(text))).toEqual(blocks);
  });

  it("reads inline bullets spread over a long line", () => {
    const blocks = timed(() => postingBlocks("Stack:" + " • a".repeat(30_000)));
    expect(blocks[0]).toEqual({ kind: "heading", text: "Stack:" });
    expect(blocks[1]).toMatchObject({ kind: "list" });
    expect(blocks[1]?.kind === "list" && blocks[1].items).toHaveLength(30_000);
  });

  it.each([
    ["unclosed links", "[a](https://" + "x".repeat(40) + " ", 2_000],
    ["unclosed bold", "**a ", 25_000],
    ["unclosed underscores", "__a ", 25_000],
    ["open brackets", "[", 100_000],
  ])("keeps every character of %s in linear time", (_name, piece, times) => {
    const text = piece.repeat(times);
    const parts = timed(() => inlineParts(text));
    expect(parts.map((part) => part.text).join("")).toBe(text);
  });
});
