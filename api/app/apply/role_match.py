"""The posting's role on another site (apply A50, issue #1028).

Production, 14 to 20 December 2026: a listing's apply link led to the employer's form of another
role, and a listing blocked by a security check or a sign in had no way on, while the same role
was open on the employer's own board. The apply agent may then apply there, to the same role only
(SPEC-apply, "The employer's own form"): before it sends, or names the send to the gate, on a site
other than the posting's, it names the job title the page shows (`apply_role_check`), and the app
compares it with the posting's here.

`same_role`: the posting's title words (`guardrails.title_key`: case, accents, punctuation and
gender markers aside) are all words of the page's title, and every other word of the page's title
is a word of the employer's name, of the posting's place, or of NEUTRAL_WORDS (a contract, a
remote or hybrid mode, a joining word). Anything else is another role, fail closed: "Senior",
"Manager", "Intern", a team or a number the posting did not say.

`board_addresses`: the addresses of the employer's board on the application systems the agent
may try (Ashby, Lever, Greenhouse, Workable, SmartRecruiters, Welcome to the Jungle, Teamtailor),
built from the employer's name in the forms those systems use.

Declared open points (each toward a refusal, so a failed run, never another role): a title the
employer writes in another language or other words than the listing ("ML Engineer" for "Machine
Learning Engineer"); a team, a level or a reference number the listing left out; a place written
otherwise ("Île-de-France" for "Paris"). An employer whose board's name differs from its own
("Example Robotics" as `exrobotics`) has no board address here: the agent finds it from the
employer's site.
"""

from app.apply import guardrails

NEUTRAL_WORDS = frozenset(
    {"and", "et", "or", "ou", "of", "de", "du", "des", "la", "le", "les", "the", "in", "a", "en",
     "at", "chez", "for", "pour", "remote", "teletravail", "hybrid", "hybride", "onsite", "site",
     "full", "time", "fulltime", "temps", "plein", "cdi", "permanent"}
)  # fmt: skip
BOARDS = (
    "https://jobs.ashbyhq.com/{slug}",
    "https://jobs.lever.co/{slug}",
    "https://job-boards.greenhouse.io/{slug}",
    "https://apply.workable.com/{slug}",
    "https://careers.smartrecruiters.com/{slug}",
    "https://www.welcometothejungle.com/fr/companies/{slug}/jobs",
    "https://{slug}.teamtailor.com/jobs",
)
TITLE_MAX = 300


def words_of(text: str | None) -> list[str]:
    return guardrails.title_key((text or "")[:TITLE_MAX]).split()


def same_role(posting_title: str, page_title: str, *, company: str = "", place: str = "") -> bool:
    """The page's title names the posting's role (the module docstring); False when either
    title holds no word."""
    wanted, shown = words_of(posting_title), words_of(page_title)
    if not wanted or not shown or any(word not in shown for word in wanted):
        return False
    allowed = NEUTRAL_WORDS | set(words_of(company)) | set(words_of(place))
    return all(word in wanted or word in allowed for word in shown)


def board_addresses(company: str) -> list[str]:
    """The employer's board on each application system, from its name without legal forms and
    spaces (`example-robotics` and `examplerobotics`); none for a name of no letter or digit."""
    words = guardrails.company_key((company or "")[:TITLE_MAX]).split()
    if not words:
        return []
    slugs = dict.fromkeys(["-".join(words), "".join(words)])
    return [board.format(slug=slug) for slug in slugs for board in BOARDS]
