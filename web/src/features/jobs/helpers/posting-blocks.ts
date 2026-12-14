/**
 * The structure of a posting's text (jobs J50): section headings, lists and paragraphs, read
 * from its lines. Pure and linear in the text's length. The text is a third party's: this only
 * decides structure, every character the person reads stays the posting's own, and the caller
 * renders each piece as React text, never as HTML. Rules and their limits: SPEC-jobs.md, "The
 * posting text on its page".
 */

export type Inline =
  { kind: "text"; text: string } | { kind: "strong"; text: string };

export type PostingBlock =
  | { kind: "heading"; text: string }
  | { kind: "paragraph"; text: string }
  | { kind: "list"; ordered: boolean; items: ListItem[] }
  | { kind: "rule" };

export type ListItem = { marker: string | null; text: string };

/** At most this many characters for a line read as a section heading. */
export const HEADING_MAX = 80;
/** At most this many characters for a line read as the heading of the list below it. */
const LEAD_MAX = 60;
/** Lines per blank line under which a text's lines are its blocks (`linesAreBlocks`). */
const BLOCK_LINES_PER_GAP = 4;

// The marks of a bulleted line: ASCII ones as markdown writes them, the typographic bullets.
const BULLET = /^[ \t]*([-*+•◦▪▫●○■□‣⁃–—·➢➤►▶✓✔])[ \t]+(\S.*)$/u;
const NUMBERED = /^[ \t]*(\d{1,3}[.)])[ \t]+(\S.*)$/;
const RULE = /^[ \t]*([-*_])(?:[ \t]*\1){2,}[ \t]*$/;
const BOLD_LINE = /^(?:\*\*|__)([^*_\n]+?)(?:\*\*|__)[ \t]*:?[ \t]*$/;
const INLINE_BULLET = /[ \t]+•[ \t]+/;
const MARKDOWN_LINK = /\[([^\]\n]{1,300})\]\((https?:\/\/[^\s)]{1,2000})\)/g;
// Markdown's emphasis: no space just inside the marks, and underscores never inside a word.
const BOLD =
  /\*\*(?=\S)([^*\n]{1,500}?)(?<=\S)\*\*|(?<![\p{L}\p{N}_])__(?=\S)([^_\n]{1,500}?)(?<=\S)__(?![\p{L}\p{N}_])/gu;

// Section names a posting writes on a line of their own, folded (`fold`): English and French.
const SECTIONS = new Set([
  "about",
  "about the company",
  "about the job",
  "about the position",
  "about the role",
  "about the team",
  "about us",
  "about you",
  "benefits",
  "compensation",
  "description",
  "job description",
  "key responsibilities",
  "nice to have",
  "our offer",
  "perks",
  "preferred qualifications",
  "qualifications",
  "requirements",
  "responsibilities",
  "skills",
  "the role",
  "what we offer",
  "what you will do",
  "what youll do",
  "who you are",
  "why join us",
  "your missions",
  "your profile",
  "your role",
  "a propos",
  "a propos de nous",
  "a propos du poste",
  "avantages",
  "ce que nous offrons",
  "ce que nous proposons",
  "competences",
  "competences requises",
  "description du poste",
  "le poste",
  "les missions",
  "missions",
  "nos avantages",
  "pourquoi nous rejoindre",
  "profil",
  "profil recherche",
  "qui sommes nous",
  "responsabilites",
  "tes missions",
  "ton profil",
  "vos missions",
  "votre profil",
  "votre role",
]);

/** A line trimmed, its space and tab runs as one space: every rule below sees a run of one
 * character, so none of them backtracks over a long run (the text may hold 200,000 characters). */
function oneSpaced(line: string): string {
  return line.trim().replace(/[ \t]+/g, " ");
}

/** A markdown heading's text ("## Benefits ##" reads "Benefits"), or null; `line` is one spaced. */
function markdownHeading(line: string): string | null {
  let level = 0;
  while (line[level] === "#") level += 1;
  if (level === 0 || level > 6 || line[level] !== " ") return null;
  let end = line.length;
  while (end > level + 1 && line[end - 1] === "#") end -= 1;
  const closed = end > level + 1 && end < line.length && line[end - 1] === " ";
  return line.slice(level + 1, closed ? end : line.length).trim() || null;
}

/** A line as the section list compares it: lower case, no accents, letters and spaces only. */
export function fold(line: string): string {
  return line
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, (gap) => (/['’]/.test(gap) ? "" : " "))
    .trim();
}

function allCaps(line: string): boolean {
  const letters = line.match(/\p{L}/gu) ?? [];
  return (
    letters.length >= 4 &&
    line === line.toLocaleUpperCase() &&
    line !== line.toLocaleLowerCase() &&
    !/[,.;!?]$/.test(line) &&
    !line.includes(",")
  );
}

/** The heading a line is, or null: a markdown heading, a bold line, a known section name, a
 * short line ending with a colon, a short line in capitals. */
export function headingOf(raw: string): string | null {
  const line = oneSpaced(raw);
  if (!line) return null;
  if (line.startsWith("#")) {
    const markdown = markdownHeading(line);
    if (markdown) return markdown;
  }
  if (line.length > HEADING_MAX) return null;
  const bold = BOLD_LINE.exec(line);
  if (bold) {
    const inner = (bold[1] ?? "").trim();
    return /:[ \t]*$/.test(line) && !inner.endsWith(":") ? `${inner}:` : inner;
  }
  if (!/[.,;!]$/.test(line) && SECTIONS.has(fold(line))) return line;
  // A label and its value on one line ("Location: Paris") is no heading: the colon ends it.
  if (
    /[^:]:$/.test(line) &&
    !/:./.test(line.slice(0, -1).replace(/https?:/g, ""))
  )
    return line;
  if (allCaps(line)) return line;
  return null;
}

function itemOf(line: string): { item: ListItem; ordered: boolean } | null {
  const numbered = NUMBERED.exec(line);
  if (numbered)
    return {
      item: { marker: numbered[1] ?? "", text: (numbered[2] ?? "").trim() },
      ordered: true,
    };
  if (/^[ \t]*(\*\*|__)/.test(line)) return null;
  const bullet = BULLET.exec(line);
  if (bullet)
    return {
      item: { marker: null, text: (bullet[2] ?? "").trim() },
      ordered: false,
    };
  return null;
}

/** A line holding two bullets or more inline ("Stack: • Python • SQL"): its lead and items. */
function inlineList(line: string): { lead: string; items: string[] } | null {
  const parts = line.split(INLINE_BULLET);
  if (parts.length < 3) return null;
  const [lead, ...items] = parts;
  const first = (lead ?? "").replace(/^[ \t]*•[ \t]*/, "");
  const kept = items.map((item) => item.trim()).filter(Boolean);
  if (kept.length < 2) return null;
  return { lead: first.trim(), items: kept };
}

/** Whether a line opens the list that follows it ("Nice to have" above "- Rust"): short, at the
 * start of a block, with no sentence's end in it. */
function leadsList(line: string, next: string | undefined): boolean {
  return (
    line.length <= LEAD_MAX &&
    !/[.,;!?]$|[.;!?]\s/.test(line) &&
    next !== undefined &&
    itemOf(next) !== null
  );
}

/** Whether each line is a block of its own: a text whose blank lines are rare (a feed's or a
 * page's text, one line per block, the title and a blank line put first by a search), rather
 * than paragraphs of several lines each. */
function linesAreBlocks(lines: string[]): boolean {
  let filled = 0;
  let gaps = 0;
  let blank = false;
  for (const line of lines) {
    if (!line.trim()) {
      blank = filled > 0;
      continue;
    }
    if (blank) gaps += 1;
    blank = false;
    filled += 1;
  }
  return gaps * BLOCK_LINES_PER_GAP < filled;
}

/**
 * The blocks of a posting's text. A blank line ends a paragraph; in a text whose lines are its
 * blocks (`linesAreBlocks`) each line is its own paragraph. Anything the rules do not name stays
 * a paragraph, as written.
 */
export function postingBlocks(text: string): PostingBlock[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n").map(oneSpaced);
  const oneLineBlocks = linesAreBlocks(lines);
  const blocks: PostingBlock[] = [];
  let paragraph: string[] = [];
  let list: { ordered: boolean; items: ListItem[] } | null = null;

  const endParagraph = () => {
    if (paragraph.length)
      blocks.push({ kind: "paragraph", text: paragraph.join("\n") });
    paragraph = [];
  };
  const endList = () => {
    if (list) blocks.push({ kind: "list", ...list });
    list = null;
  };
  const addItem = (item: ListItem, ordered: boolean) => {
    endParagraph();
    if (list && list.ordered !== ordered) endList();
    list ??= { ordered, items: [] };
    list.items.push(item);
  };

  for (const [index, line] of lines.entries()) {
    if (!line) {
      endParagraph();
      endList();
      continue;
    }
    if (RULE.test(line)) {
      endParagraph();
      endList();
      blocks.push({ kind: "rule" });
      continue;
    }
    const found = itemOf(line);
    if (found) {
      addItem(found.item, found.ordered);
      continue;
    }
    const heading =
      headingOf(line) ??
      (paragraph.length === 0 && leadsList(line, lines[index + 1])
        ? line
        : null);
    if (heading) {
      endParagraph();
      endList();
      blocks.push({ kind: "heading", text: heading });
      continue;
    }
    const inline = inlineList(line);
    if (inline) {
      endParagraph();
      endList();
      if (inline.lead) {
        const lead = headingOf(inline.lead);
        blocks.push(
          lead
            ? { kind: "heading", text: lead }
            : { kind: "paragraph", text: inline.lead },
        );
      }
      for (const item of inline.items)
        addItem({ marker: null, text: item }, false);
      endList();
      continue;
    }
    endList();
    paragraph.push(line);
    if (oneLineBlocks) endParagraph();
  }
  endParagraph();
  endList();
  return blocks;
}

/** A piece of text with its markdown bold read, and a markdown link shown as its words and its
 * address (never a link: the address is the posting's, shown as text). */
export function inlineParts(text: string): Inline[] {
  const plain = text.replace(MARKDOWN_LINK, "$1 ($2)");
  const parts: Inline[] = [];
  let at = 0;
  for (const match of plain.matchAll(BOLD)) {
    const inner = match[1] ?? match[2] ?? "";
    if (!inner.trim()) continue;
    if (match.index > at)
      parts.push({ kind: "text", text: plain.slice(at, match.index) });
    parts.push({ kind: "strong", text: inner });
    at = match.index + match[0].length;
  }
  if (at < plain.length) parts.push({ kind: "text", text: plain.slice(at) });
  return parts;
}
