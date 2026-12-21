"""The posting's role on another site (apply A50, issue #1028).

Production, 14 to 20 December 2026: a listing's apply link led to the employer's form of another
role, and a listing blocked by a security check or a sign in had no way on, while the same role
was open on the employer's own board. The apply agent may then apply there, to the same role only
(SPEC-apply, "The employer's own form"): before it sends, or names the send to the gate, on a site
other than the posting's, it names the job title the page shows (`apply_role_check`), and the app
compares it with the posting's here.

`same_role` reads each title as parts cut at its separators (a comma, a bar, a slash, brackets, a
colon, a dash between spaces), after `guardrails.title_key`'s folding (case, accents, punctuation
and gender markers aside). A part is a decoration when, once the employer's name and the posting's
place are taken out of it, only NEUTRAL_WORDS stay (a contract, a remote or hybrid mode, a joining
word): "Paris", "CDI", "(Remote)", "Example Robotics". Inside a role's part, a joining word is
never the role's, and a mode or contract word (MODE_WORDS) only in the part's trailing run, after
its last other word ("Applied AI Engineer Remote"): before or between the role's words it is one of
them ("Site Reliability", "Hybrid Cloud", "Full Stack"). The employer's name counts only as its
whole run of words (the name, or `guardrails.company_key` when that keeps two words or more), and
the place only as whole comma separated parts of the posting's location: their single words never
pass ("Senior" for the employer "Senior plc", "Grad" for "New York, Grad"). In the other parts, the
role's, the employer's run counts only after "at" or "chez". The posting's role is the words of its
role parts as `role_of` reads them; the page's title names it when its role parts, read the same
way, hold every one of them and no other word. Anything else is another role, fail closed: "Senior",
"Manager", "Intern", a team, a place or a number the posting did not say.

`board_addresses`: the addresses of the employer's board on the application systems the agent
may try (Ashby, Lever, Greenhouse, Workable, SmartRecruiters, Welcome to the Jungle, Teamtailor),
built from the employer's name in the forms those systems use.

Declared open points (each toward a refusal, so a failed run, never another role): a title the
employer writes in another language or other words than the listing ("ML Engineer" for "Machine
Learning Engineer"); a team, a level or a reference number the listing left out; a place written
otherwise ("Île-de-France" for "Paris"), or glued to the role with no separator ("Data Engineer
Paris"); a mode word ahead of the role ("Remote Data Engineer" for "Data Engineer"). An employer
whose board's name differs from its own ("Example Robotics" as `exrobotics`) has no board address
here: the agent finds it from the employer's site. Toward a pass: a part that is a whole part of
the posting's place or the employer's whole name though it reads as a level ("Data Engineer, Lead"
for the employer "Lead").
"""

import re

from app.apply import guardrails

JOINING_WORDS = frozenset(
    {"and", "et", "or", "ou", "of", "de", "du", "des", "la", "le", "les", "the", "in", "a", "en",
     "at", "chez", "for", "pour"}
)  # fmt: skip
MODE_WORDS = frozenset(
    {"remote", "teletravail", "hybrid", "hybride", "onsite", "site", "full", "time", "fulltime",
     "temps", "plein", "cdi", "permanent"}
)  # fmt: skip
NEUTRAL_WORDS = JOINING_WORDS | MODE_WORDS
EMPLOYER_AFTER = frozenset({"at", "chez"})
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
# Nouns that name a job, in the folded forms of `words_of` (English, French, German): a heading
# holding one reads as a job title. Words a form's step also uses ("stage", "driver") are left out.
JOB_NOUNS = frozenset(
    {"engineer", "developer", "programmer", "architect", "designer", "analyst", "scientist",
     "researcher", "manager", "director", "head", "lead", "officer", "owner", "president", "vp",
     "ceo", "cto", "cfo", "coo", "consultant", "specialist", "expert", "administrator",
     "technician", "coordinator", "representative", "executive", "accountant", "auditor",
     "recruiter", "writer", "editor", "assistant", "intern", "internship", "apprentice",
     "trainee", "operator", "advisor", "adviser", "tester", "ingenieur", "ingenieure",
     "developpeur", "developpeuse", "architecte", "analyste", "consultante", "chef",
     "responsable", "directeur", "directrice", "technicien", "technicienne", "commercial",
     "commerciale", "charge", "chargee", "conseiller", "conseillere", "gestionnaire",
     "comptable", "juriste", "assistante", "stagiaire", "alternant", "alternante", "alternance",
     "apprenti", "apprentie", "vendeur", "vendeuse", "redacteur", "redactrice", "concepteur",
     "conceptrice", "auditeur", "auditrice", "acheteur", "acheteuse", "recruteur", "recruteuse",
     "coordinateur", "coordinatrice", "administrateur", "administratrice", "operateur",
     "operatrice", "entwickler", "entwicklerin", "leiter", "leiterin", "berater", "beraterin",
     "werkstudent", "praktikant", "praktikantin"}
)  # fmt: skip
# A hyphen inside a word ("Full-Stack") joins it; one between spaces or at an end cuts.
SEPARATORS = re.compile(r"[,;|/()\[\]{}:\u00b7\u2022\u2013\u2014]|(?:^|\s)-+(?:\s|$)")

Run = tuple[str, ...]


def words_of(text: str | None) -> list[str]:
    return guardrails.title_key((text or "")[:TITLE_MAX]).split()


def parts_of(text: str | None) -> list[list[str]]:
    """The title's parts between separators, each as its folded words; empty parts dropped."""
    marked = guardrails.ungendered((text or "")[:TITLE_MAX])
    return [
        words for part in SEPARATORS.split(marked) if (words := guardrails.title_key(part).split())
    ]


def employer_runs(company: str) -> list[Run]:
    """The employer's whole name, and its name without legal forms when that keeps two words or
    more: "Senior plc" is never the run "senior"."""
    runs = {tuple(words_of(company))}
    key = tuple(guardrails.company_key((company or "")[:TITLE_MAX]).split())
    if len(key) >= 2:
        runs.add(key)
    return sorted((run for run in runs if run), key=len, reverse=True)


def place_runs(place: str) -> list[Run]:
    """The whole comma separated parts of the posting's location."""
    runs = {tuple(words_of(part)) for part in (place or "")[:TITLE_MAX].split(",")}
    return sorted((run for run in runs if run), key=len, reverse=True)


def without(words: list[str], runs: list[Run], after: frozenset[str] = frozenset()) -> list[str]:
    """`words` with each whole run of `runs` taken out; with `after`, only a run that follows one
    of those words, taken out with it."""
    out: list[str] = []
    at = 0
    while at < len(words):
        lead = 1 if after else 0
        if not after or words[at] in after:
            run = next((r for r in runs if tuple(words[at + lead : at + lead + len(r)]) == r), None)
            if run is not None:
                at += lead + len(run)
                continue
        out.append(words[at])
        at += 1
    return out


def role_of(part: list[str]) -> list[str]:
    """A role part's own words: its trailing run of NEUTRAL_WORDS and its joining words left out,
    a mode or contract word before its last other word kept."""
    end = len(part)
    while end and part[end - 1] in NEUTRAL_WORDS:
        end -= 1
    return [word for word in part[:end] if word not in JOINING_WORDS]


def role_words(title: str, company: str, place: str) -> list[list[str]]:
    """The title's role parts: those but its decorations, each without "at" or "chez" and the
    employer's run, as `role_of` reads them."""
    employer, places = employer_runs(company), place_runs(place)
    roles = []
    for part in parts_of(title):
        rest = without(without(part, employer), places)
        if all(word in NEUTRAL_WORDS for word in rest):
            continue
        roles.append(role_of(without(part, employer, EMPLOYER_AFTER)))
    return roles


def same_role(posting_title: str, page_title: str, *, company: str = "", place: str = "") -> bool:
    """The page's title names the posting's role (the module docstring); False when the
    posting's title holds no word of a role."""
    wanted = {word for part in role_words(posting_title, company, place) for word in part}
    if not wanted:
        return False
    shown = {word for part in role_words(page_title, company, place) for word in part}
    return shown == wanted


def reads_as_role(heading: str, posting_title: str, *, company: str = "", place: str = "") -> bool:
    """A heading reads as a job title when one of its words, a plural's "s" aside, is a job's
    noun (JOB_NOUNS) or the last word of a role part of the posting's title ("Engineer" of
    "Data Engineer", "Growth" of "Head of Growth")."""
    nouns = JOB_NOUNS | {part[-1] for part in role_words(posting_title, company, place) if part}
    return any(word in nouns or word.removesuffix("s") in nouns for word in words_of(heading))


def names_another_role(
    heading: str, posting_title: str, *, company: str = "", place: str = ""
) -> bool:
    """A page's main heading reads as a job title (`reads_as_role`) that `same_role` refuses
    against the posting's: a page the checked trail does not reach by a click."""
    found = {"company": company, "place": place}
    return reads_as_role(heading, posting_title, **found) and not same_role(
        posting_title, heading, **found
    )


def board_addresses(company: str) -> list[str]:
    """The employer's board on each application system, from its name without legal forms and
    spaces (`example-robotics` and `examplerobotics`); none for a name of no letter or digit."""
    words = guardrails.company_key((company or "")[:TITLE_MAX]).split()
    if not words:
        return []
    slugs = dict.fromkeys(["-".join(words), "".join(words)])
    return [board.format(slug=slug) for slug in slugs for board in BOARDS]
