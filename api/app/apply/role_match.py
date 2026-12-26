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

Source decorations (A53, issue #1034) are taken off both titles before their parts are read
(`undecorated`). A segment after a bar (`|`, or the broken bar `¦` some feeds write) is the
source's when it is a date (2026-11-17, 17/11/2026), whole parts of the posting's place followed
by a country of COUNTRIES ("Paris,FR"), or the employer's name followed by a word of GROUP_WORDS
("Example Group" for "Example SAS"); the employer's whole name and the posting's place there are
decorations as in any part. A leading bracketed tag is the employer's team ("[ Example Labs ] -")
when it holds two words or more, its first the first word of the employer's name, and none of
them a job's noun, a level or contract of LEVEL_WORDS, or a number. Any other segment or tag
stays a role part, so a level, a team or a place the posting did not say still refuses.

`board_addresses`: the addresses of the employer's board on the application systems the agent
may try (Ashby, Lever, Greenhouse, Workable, SmartRecruiters, Welcome to the Jungle, Teamtailor),
built from the employer's name in the forms those systems use.

`names_another_role` reads a page's main heading after a lead of APPLY_LEAD ("Apply for",
"Postuler :"): a job's noun of JOB_NOUNS, a German compound ending in one of GLUED_NOUNS, or one
of QUALIFIED_NOUNS used as a job's ("Member of Technical Staff", not "Become a member") makes it
read as a job title.

Declared open points (each toward a refusal, so a failed run, never another role): a title the
employer writes in another language or other words than the listing ("ML Engineer" for "Machine
Learning Engineer"); a team, a level or a reference number the listing left out; a place written
otherwise ("Île-de-France" for "Paris"), or glued to the role with no separator ("Data Engineer
Paris"); a mode word ahead of the role ("Remote Data Engineer" for "Data Engineer"). An employer
whose board's name differs from its own ("Example Robotics" as `exrobotics`) has no board address
here: the agent finds it from the employer's site. Toward a pass: a part that is a whole part of
the posting's place or the employer's whole name though it reads as a level ("Data Engineer, Lead"
for the employer "Lead"). Source decorations toward a refusal: a date in words ("17 Nov 2026") or
in brackets, a country outside COUNTRIES or with no place of the posting before it, a team tag
in parentheses or not at the title's start, a team tag not led by the employer's first word.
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
     "researcher", "manager", "director", "head", "chief", "lead", "officer", "owner", "president",
     "vp", "ceo", "cto", "cfo", "coo", "consultant", "specialist", "expert", "administrator",
     "technician", "coordinator", "representative", "executive", "accountant", "auditor",
     "recruiter", "writer", "editor", "assistant", "intern", "internship", "apprentice",
     "trainee", "operator", "advisor", "adviser", "tester", "hacker", "agent", "nurse",
     "teacher", "professor", "lecturer", "tutor", "coach", "trainer", "instructor", "educator",
     "clerk", "cashier", "waiter", "waitress", "bartender", "barista", "doctor",
     "physician", "pharmacist", "therapist", "psychologist", "dentist", "lawyer", "attorney",
     "paralegal", "secretary", "receptionist", "planner", "buyer", "marketer", "strategist",
     "producer", "animator", "illustrator", "photographer", "translator", "interpreter",
     "mechanic", "electrician", "plumber", "welder", "carpenter", "machinist", "technologist",
     "economist", "statistician", "mathematician", "physicist", "chemist", "biologist",
     "supervisor", "superintendent", "foreman", "worker", "courier", "salesperson", "evangelist",
     "librarian", "curator", "treasurer", "actuary", "underwriter", "broker", "banker", "trader",
     "investigator", "inspector", "surveyor", "caregiver", "housekeeper", "cleaner", "janitor",
     "ingenieur", "ingenieure", "developpeur", "developpeuse", "architecte", "analyste",
     "consultante", "chef", "responsable", "directeur", "directrice", "technicien",
     "technicienne", "commercial", "commerciale", "charge", "chargee", "conseiller",
     "conseillere", "gestionnaire", "comptable", "juriste", "assistante", "stagiaire",
     "alternant", "alternante", "alternance", "apprenti", "apprentie", "vendeur", "vendeuse",
     "redacteur", "redactrice", "concepteur", "conceptrice", "auditeur", "auditrice", "acheteur",
     "acheteuse", "recruteur", "recruteuse", "coordinateur", "coordinatrice", "administrateur",
     "administratrice", "operateur", "operatrice", "infirmier", "infirmiere", "professeur",
     "professeure", "enseignant", "enseignante", "formateur", "formatrice", "educateur",
     "educatrice", "medecin", "pharmacien", "pharmacienne", "avocat", "avocate", "secretaire",
     "collaborateur", "collaboratrice", "animateur", "animatrice", "serveur", "serveuse",
     "cuisinier", "cuisiniere", "caissier", "caissiere", "livreur", "livreuse", "magasinier",
     "magasiniere", "preparateur", "preparatrice", "ouvrier", "ouvriere", "mecanicien",
     "mecanicienne", "electricien", "electricienne", "graphiste", "traducteur", "traductrice",
     "notaire", "controleur", "controleuse", "inspecteur", "inspectrice", "superviseur",
     "superviseuse", "soignant", "soignante", "entwickler", "entwicklerin", "leiter", "leiterin",
     "berater", "beraterin", "werkstudent", "werkstudentin", "praktikant", "praktikantin",
     "mitarbeiter", "mitarbeiterin", "ingenieurin", "techniker", "technikerin", "referent",
     "referentin", "sachbearbeiter", "sachbearbeiterin", "fachkraft", "kaufmann", "kauffrau",
     "verkaufer", "verkauferin", "lehrer", "lehrerin", "pfleger", "pflegerin", "arzt", "arztin",
     "elektriker", "elektrikerin", "mechaniker", "mechanikerin", "buchhalter", "buchhalterin",
     "assistent", "assistentin", "managerin"}
)  # fmt: skip
# German glues a job's noun to its field ("Softwareentwickler", "Projektleiterin"): a word that
# ends with one of these after three letters or more reads as a job title too.
GLUED_NOUNS = frozenset(
    {"entwickler", "entwicklerin", "leiter", "leiterin", "berater", "beraterin", "ingenieur",
     "ingenieurin", "manager", "managerin", "mitarbeiter", "mitarbeiterin", "techniker",
     "technikerin", "referent", "referentin", "sachbearbeiter", "sachbearbeiterin", "fachkraft",
     "kaufmann", "kauffrau", "verkaufer", "verkauferin", "lehrer", "lehrerin", "pfleger",
     "pflegerin", "elektriker", "mechaniker", "buchhalter", "buchhalterin", "assistent",
     "assistentin", "praktikant", "praktikantin", "werkstudent", "werkstudentin"}
)  # fmt: skip
# Nouns a form's step or a site's menu also uses ("Become a member", "Our partners", "Staff
# only"): one reads as a job title only in the singular, after a word that is no determiner
# ("Business Partner", "Technical Staff") or before "of" ("Member of Technical Staff").
QUALIFIED_NOUNS = frozenset(
    {"member", "staff", "partner", "associate", "fellow", "advocate", "membre", "partenaire",
     "associe", "associee", "mitglied", "partnerin"}
)  # fmt: skip
DETERMINERS = JOINING_WORDS | frozenset(
    {"an", "our", "your", "my", "their", "its", "his", "her", "this", "that", "become", "join",
     "new", "devenir", "rejoindre", "un", "une", "nos", "vos", "notre", "votre", "mon", "ma",
     "mes", "ses", "leur", "leurs", "ce", "cet", "cette", "ein", "eine", "einen", "unser",
     "unsere", "ihr", "ihre", "werden", "als"}
)  # fmt: skip
QUALIFIED_BY = frozenset({"of", "de", "du", "des"})
# What a form or a posting's page writes ahead of the role it applies to: "Apply for <title>",
# "Postuler : <title>", "Candidature au poste de <title>", "Bewerbung als <title>". The heading
# is read as the title after it.
APPLY_LEAD = re.compile(
    r"^\W*(?:"
    r"(?:apply(?:\s+now)?|applying|application|job\s+application)\s+(?:for|to)\b"
    r"(?:\s+(?:the|this))?(?:\s+(?:job|role|position|post)\b)?(?:\s+of\b)?"
    r"|apply(?:\s+now)?\s*:"
    r"|(?:postuler|postulez|candidater|candidature|je\s+postule)\b"
    r"(?:\s+(?:[aà]|au|pour|en\s+tant\s+que)\b)?"
    r"(?:\s*(?:(?:l['\u2019]\s*|cette\s+|une\s+)?offre|(?:(?:ce|le)\s+)?poste)\b)?"
    r"(?:\s+(?:de|d['\u2019]))?"
    r"|(?:bewerbung|jetzt\s+bewerben|bewerben)\b(?:\s+(?:als|f[uü]r|auf)\b)?"
    r"(?:\s+(?:die|eine)\s+stelle(?:\s+als)?\b)?"
    r")\s*:?",
    re.IGNORECASE,
)
# A hyphen inside a word ("Full-Stack") joins it; one between spaces or at an end cuts.
SEPARATORS = re.compile(r"[,;|\u00a6/()\[\]{}:\u00b7\u2022\u2013\u2014]|(?:^|\s)-+(?:\s|$)")
BARS = re.compile(r"[|\u00a6]")
TEAM_TAG = re.compile(r"\s*\[([^\[\]]*)\]")
DATE = re.compile(
    r"\s*(?:(?P<y>\d{4})[-/.](?P<m>\d{1,2})[-/.](?P<d>\d{1,2})"
    r"|(?P<d2>\d{1,2})[-/.](?P<m2>\d{1,2})[-/.](?P<y2>\d{4}))"
    r"(?:[ t]\d{1,2}:\d{2}(?::\d{2})?(?:z|[+-]\d{2}:?\d{2})?)?\s*",
    re.IGNORECASE,
)
# Countries a feed writes after a place, in the folded words of `words_of`; codes that are also
# a team or a word ("IT", "NO", "AT", "SE", "IN") are left out.
COUNTRIES = frozenset(
    {("fr",), ("france",), ("be",), ("belgique",), ("belgium",), ("ch",), ("suisse",),
     ("switzerland",), ("schweiz",), ("lu",), ("luxembourg",), ("de",), ("germany",),
     ("deutschland",), ("allemagne",), ("es",), ("spain",), ("espana",), ("espagne",), ("nl",),
     ("netherlands",), ("nederland",), ("pays", "bas"), ("gb",), ("uk",), ("united", "kingdom"),
     ("royaume", "uni"), ("ie",), ("ireland",), ("irlande",), ("pt",), ("portugal",), ("us",),
     ("usa",), ("united", "states"), ("etats", "unis"), ("ca",), ("canada",), ("italy",),
     ("italia",), ("italie",), ("austria",), ("osterreich",), ("autriche",), ("pl",),
     ("poland",), ("pologne",), ("dk",), ("denmark",), ("danemark",), ("fi",), ("finland",),
     ("finlande",), ("sweden",), ("suede",), ("norway",), ("norvege",)}
)  # fmt: skip
GROUP_WORDS = frozenset({"group", "groupe", "gruppe", "groep", "holding"})
# Words that make a bracketed tag a level or a contract rather than the employer's team.
LEVEL_WORDS = frozenset(
    {"senior", "junior", "sr", "jr", "principal", "staff", "lead", "head", "mid", "confirme",
     "confirmee", "experimente", "experimentee", "debutant", "debutante", "entry", "graduate",
     "grad", "intern", "internship", "stage", "stagiaire", "alternance", "alternant",
     "alternante", "apprenti", "apprentie", "apprentice", "apprenticeship", "trainee",
     "freelance", "contractor", "contract", "cdd", "interim", "vie", "werkstudent", "praktikum",
     "i", "ii", "iii", "iv"}
)  # fmt: skip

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


def is_date(segment: str) -> bool:
    found = DATE.fullmatch(segment)
    if not found:
        return False
    month, day = (int(found["m"] or found["m2"]), int(found["d"] or found["d2"]))
    return 1 <= month <= 12 and 1 <= day <= 31


def is_place(segment: str, places: list[Run]) -> bool:
    """Whole parts of the posting's place, then countries of COUNTRIES only: "Paris,FR"."""
    runs = [tuple(words_of(part)) for part in segment.split(",")]
    runs = [run for run in runs if run]
    named = 0
    while named < len(runs) and runs[named] in places:
        named += 1
    return named > 0 and all(run in COUNTRIES for run in runs[named:])


def is_group(segment: str, company: str) -> bool:
    """The employer's name without legal forms, then a word of GROUP_WORDS at least: "Example
    Group" for the employer "Example SAS"; never the name alone, nor one of its words."""
    words = words_of(segment)
    key = guardrails.company_key((company or "")[:TITLE_MAX]).split()
    rest = words[len(key) :]
    return bool(key) and words[: len(key)] == key and bool(rest) and set(rest) <= GROUP_WORDS


def employer_tag(tag: str, company: str) -> bool:
    """A bracketed tag that names the employer's team: two words or more, led by the first word
    of the employer's name, none a job's noun, a level, a contract or a number."""
    words = words_of(tag)
    lead = guardrails.company_key((company or "")[:TITLE_MAX]).split()[:1]
    if len(words) < 2 or words[:1] != lead or lead[0] in NEUTRAL_WORDS:
        return False
    return not any(
        word in LEVEL_WORDS or word.isdigit() or _names_a_job(words, at, JOB_NOUNS)
        for at, word in enumerate(words)
    )


def undecorated(title: str | None, company: str, place: str) -> str:
    """The title without its source decorations (the module docstring): a leading employer's
    team tag, and the segments after a bar that are a date or the posting's place and country."""
    text = (title or "")[:TITLE_MAX]
    tag = TEAM_TAG.match(text)
    if tag and employer_tag(tag[1], company):
        text = text[tag.end() :]
    head, *tail = BARS.split(text)
    places = place_runs(place)
    kept = [
        part for part in tail
        if not (is_date(part) or is_place(part, places) or is_group(part, company))
    ]  # fmt: skip
    return "|".join([head, *kept])


def role_words(title: str, company: str, place: str) -> list[list[str]]:
    """The title's role parts: those but its decorations, each without "at" or "chez" and the
    employer's run, as `role_of` reads them."""
    employer, places = employer_runs(company), place_runs(place)
    roles = []
    for part in parts_of(undecorated(title, company, place)):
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


def job_nouns(posting_title: str, company: str = "", place: str = "") -> frozenset[str]:
    """JOB_NOUNS and the last word of each role part of the posting's title ("Engineer" of "Data
    Engineer", "Growth" of "Head of Growth")."""
    own = {part[-1] for part in role_words(posting_title, company, place) if part}
    return JOB_NOUNS | own


def _names_a_job(words: list[str], at: int, nouns: frozenset[str]) -> bool:
    word = words[at]
    if word in nouns or word.removesuffix("s") in nouns:
        return True
    if any(len(word) >= len(end) + 3 and word.endswith(end) for end in GLUED_NOUNS):
        return True
    if word not in QUALIFIED_NOUNS:
        return False
    before = words[at - 1] if at else ""
    after = words[at + 1] if at + 1 < len(words) else ""
    return bool(before and before not in DETERMINERS) or after in QUALIFIED_BY


def reads_as_role(
    heading: str, posting_title: str, *, company: str = "", place: str = "",
    nouns: frozenset[str] | None = None,
) -> bool:  # fmt: skip
    """A heading reads as a job title when one of its words is a job's noun: one of `job_nouns`
    (a plural's "s" aside), a German compound ending in one of GLUED_NOUNS, or one of
    QUALIFIED_NOUNS where it names a job."""
    found = nouns if nouns is not None else job_nouns(posting_title, company, place)
    words = words_of(heading)
    return any(_names_a_job(words, at, found) for at in range(len(words)))


def after_apply_lead(heading: str) -> str:
    """The heading without a lead of APPLY_LEAD ("Apply for", "Postuler :")."""
    return APPLY_LEAD.sub("", (heading or "")[:TITLE_MAX], count=1)


def names_another_role(
    heading: str, posting_title: str, *, company: str = "", place: str = ""
) -> bool:
    """A page's main heading, read after a lead of APPLY_LEAD, reads as a job title
    (`reads_as_role`) that `same_role` refuses against the posting's: a page the checked trail
    does not reach by a click."""
    found = {"company": company, "place": place}
    heading = after_apply_lead(heading)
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
