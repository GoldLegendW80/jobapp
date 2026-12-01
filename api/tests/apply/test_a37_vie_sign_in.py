"""A37: a signed out offer page of the review only wizards is a sign in wall, and the site's own
search box, menus and footer are never fields of the form.

The snapshots below are what Chromium shows of the invented pages of tests/browser_pages/a37/
(`api/tests/browser/test_a37_native.py` reads the same pages on real Chromium)."""

import asyncio

import pytest

from app.apply import signin
from app.apply.ats import base, generic
from app.apply.ats.google_careers import GoogleCareers
from app.apply.ats.vie import Vie
from app.apply.ats.workday import Workday
from app.browser.handoff import Outcome
from tests.apply.a15_support import BASE, url

SEARCH = """- generic [ref=e1]:
  - searchbox "search through site content" [ref=e2]
  - button "Rechercher" [ref=e3]
"""
HEADER = """- banner [ref=e4]:
  - link "Mon VIE, site inventé" [ref=e5]:
    - /url: /a37/
  - navigation [ref=e6]:
    - link "Offres" [ref=e7]:
      - /url: /a37/offres
    - link "{who}" [ref=e8]:
      - /url: {where}
"""
FOOTER = """- contentinfo [ref=e13]:
  - link "Mentions légales" [ref=e14]:
    - /url: /a37/mentions
  - generic [ref=e15]:
    - text: Langue
    - combobox "Langue" [ref=e16]:
      - option "Français" [selected]
      - option "English"
  - generic [ref=e17]:
    - text: Lettre d'information
    - textbox "Lettre d'information" [ref=e18]
  - button "S'abonner" [ref=e19]
"""
OFFER = """- main [ref=e9]:
  - heading "Ingénieure robotique (VIE)" [level=1] [ref=e10]
  - paragraph [ref=e11]: Example Robotics, Lyon. Mission de 12 mois.
"""
APPLY_TO_LOGIN = """  - link "Postuler" [ref=e12]:
    - /url: /a37/connexion?retour=offre-990001
"""
PANEL = """  - form "Postuler" [ref=e20]:
    - generic [ref=e21]:
      - text: Message de motivation
      - textbox "Message de motivation" [ref=e22]
    - button "Envoyer ma candidature" [ref=e23]
"""
SIGN_IN = HEADER.format(who="Se connecter", where="/a37/connexion?retour=offre-990001")
SIGNED_OUT = SEARCH + SIGN_IN + OFFER + APPLY_TO_LOGIN + FOOTER
SIGNED_IN = (
    HEADER.format(who="Mon espace", where="/a37/espace").replace(
        "  - navigation",
        '  - search [ref=e30]:\n    - searchbox "search through site content" [ref=e31]\n'
        '    - button "Rechercher" [ref=e32]\n  - navigation',
    )
    + OFFER
    + PANEL
    + FOOTER
)


def link(name: str, where: str, indent: str = "  ") -> str:
    return f'{indent}- link "{name}" [ref=e40]:\n{indent}  - /url: {where}\n'


# Signed out: no application form, no field of the page's own, and a way to sign in.
SIGNED_OUT_PAGES = [
    SIGNED_OUT,
    SEARCH + SIGN_IN + OFFER + FOOTER,  # the header's sign in alone
    SEARCH + OFFER + APPLY_TO_LOGIN + FOOTER,  # the Apply link to the login page alone
    OFFER + link("Postuler", "https://auth.example.org/login?next=/offres/990001"),
    OFFER + link("Apply", "/fr/connexion/"),
    OFFER + link("Je postule", "/auth/realms/candidats/protocol/openid-connect/auth"),
    OFFER + link("Apply now", "/sign-in?redirect=%2Foffres%2F990001"),
    OFFER + link("Postuler", "/oauth2/authorize"),
    OFFER + link("Submit application", "/SSO/start"),
    HEADER.format(who="Sign In", where="/signin") + OFFER,  # Workday's header
    HEADER.format(who="Log in", where="/account") + OFFER,
    HEADER.format(who="Connexion", where="/espace") + OFFER,
    OFFER + '- contentinfo:\n  - link "Connectez-vous" [ref=e41]\n',
    OFFER + '  - button "Se connecter pour postuler" [ref=e42]\n',
    HEADER.format(who="Identifiez-vous", where="/x") + OFFER,
    HEADER.format(who="SE CONNECTER", where="/x") + OFFER,  # case
    HEADER.format(who="Se  connecter", where="/x") + OFFER,  # spacing
    SEARCH + SIGN_IN + OFFER + '- generic:\n  - textbox "Rechercher une offre" [ref=e43]\n',
]
NOT_SIGNED_OUT_PAGES = [
    SIGNED_IN,  # the candidate panel
    SEARCH + OFFER + FOOTER,  # no way to sign in: as before (the fallback, then the assistant)
    OFFER + link("Postuler", "/offres/990001/candidature"),  # an Apply that is no login
    OFFER + link("Postuler", "/connexions-internationales"),  # a longer word
    OFFER + link("Apply", "/jobs/authors"),
    OFFER + link("Apply", "/connecting-people"),
    OFFER + link("Read more", "/connexion"),  # a link to the login that is no Apply
    OFFER + '  - button "Postuler" [ref=e44]\n',  # declared: a button gives no address
    # a field of the page's own beside the header's sign in: a guest form
    SIGN_IN + OFFER + '  - textbox "First name" [ref=e45]\n',
    SIGN_IN + OFFER + '  - searchbox "Location" [ref=e46]\n',
    SIGN_IN + OFFER + '  - textbox "Research experience" [ref=e47]\n',
    # a closed posting is said so by the visit, never a sign in
    SIGN_IN + '- main:\n  - heading "This job is no longer available" [ref=e48]\n',
    SIGN_IN + OFFER + '  - dialog "Apply":\n    - textbox "Email" [ref=e49]\n',
]


@pytest.mark.parametrize("adapter", [Vie, Workday, GoogleCareers])
@pytest.mark.parametrize("page", SIGNED_OUT_PAGES)
def test_a_signed_out_offer_page_is_a_sign_in_wall(adapter, page):
    assert adapter(BASE).pending_at(base.parse_snapshot(page)) == "signin"


@pytest.mark.parametrize("adapter", [Vie, Workday, GoogleCareers])
@pytest.mark.parametrize("page", NOT_SIGNED_OUT_PAGES)
def test_a_page_with_a_form_a_field_or_no_way_to_sign_in_is_no_wall(adapter, page):
    assert adapter(BASE).pending_at(base.parse_snapshot(page)) == ""


def test_a_link_keeps_its_address():
    root = base.parse_snapshot(SIGNED_OUT)
    links = {n.name: n.url for n in root.walk() if n.role == "link"}
    assert links["Postuler"] == "/a37/connexion?retour=offre-990001"
    assert links["Mentions légales"] == "/a37/mentions"
    assert all(n.url == "" for n in root.walk() if n.role != "link")


class Page:
    """The invented VIE offer, signed out until the person signs in."""

    def __init__(self, signed_in: bool = False) -> None:
        self.signed_in = signed_in
        self.url = ""
        self.acts: list[str] = []

    async def navigate(self, where):
        self.url = where
        return {"ok": True}

    async def snapshot(self):
        page = SIGNED_IN if self.signed_in else SIGNED_OUT
        return {"ok": True, "snapshot": page, "url": self.url, "native_files": {}}

    async def _act(self, *args, **kwargs):
        self.acts.append(str(args))
        return {"ok": False, "error": "form_changed"}

    click = type = select_option = check = upload = press_key = _act


def test_the_signed_out_vie_page_ends_needs_person_signin_with_nothing_typed():
    async def go():
        page = Page()
        adapter = Vie(BASE)
        assert await adapter.open(page, url("vie")) == ""
        report = await adapter.fill_form(page, None)
        assert (report.stopped, report.needs_person) == ("needs_person", "signin")
        assert report.outcomes == []
        assert page.acts == []

    asyncio.run(go())


@pytest.mark.parametrize("code", ["nobody_watching", "signin_cancelled", "signin_timeout"])
def test_nobody_signs_in_and_the_run_stops_on_the_wall(code):
    async def go():
        page, adapter, asked = Page(), Vie(BASE), []

        async def ask(tools, host, reason):
            asked.append(host)
            return Outcome(code)

        tools = signin.Tools(page, url("vie"), request=ask, adapter=adapter)
        assert await adapter.open(tools, url("vie")) == ""
        report = await adapter.fill_form(tools, None)
        assert asked == ["atsforms"]
        assert (report.stopped, report.needs_person) == ("needs_person", "signin")
        assert page.acts == []

    asyncio.run(go())


def test_the_hand_off_then_the_same_page_reaches_the_sites_panel():
    async def go():
        page, adapter, asked = Page(), Vie(BASE), []

        async def ask(tools, host, reason):
            asked.append(host)
            page.signed_in = True  # the person signed in in the live view
            return Outcome("signed_in")

        tools = signin.Tools(page, url("vie"), request=ask, adapter=adapter)
        assert await adapter.open(tools, url("vie")) == ""
        found, code = await adapter.discover(tools)
        assert asked == ["atsforms"]
        assert page.url == url("vie")
        assert code == ""
        assert found.root is not None
        assert found.root.name == "Postuler"
        assert [f.label for f in found.fields] == ["Message de motivation"]
        assert found.submit_refs == ["e23"]

    asyncio.run(go())


def fields_read(snapshot: str) -> list[str]:
    async def go():
        class Shot:
            async def snapshot(self):
                return {"ok": True, "snapshot": snapshot, "native_files": {}}

        found, code = await generic.Generic().read(Shot())
        assert code == ""
        return [f.label for f in found.fields] + [s.label for s in found.skipped]

    return asyncio.run(go())


SUBSCRIBE = '- contentinfo:\n  - textbox "Email" [ref=e4]\n  - button "Subscribe"\n'
FORM = '- form "Application":\n  - textbox "Full name" [ref=e2]\n  - button "Submit" [ref=e3]\n'
# What the fill and the answers read: the site's search box, menus and footer are never fields.
SITE_TABLE = [
    (SIGNED_OUT, []),
    (SIGNED_IN, ["Message de motivation"]),
    ('- searchbox "search through site content" [ref=e1]\n' + FORM, ["Full name"]),
    ('- textbox "Rechercher une offre" [ref=e1]\n' + FORM, ["Full name"]),
    ('- textbox "Search" [ref=e1]\n' + FORM, ["Full name"]),
    ('- textbox "Suche" [ref=e1]\n' + FORM, ["Full name"]),
    ("- searchbox [ref=e1]\n" + FORM, ["Full name"]),
    ('- search:\n  - searchbox "Search jobs" [ref=e1]\n' + FORM, ["Full name"]),
    ('- search:\n  - textbox "Keywords" [ref=e1]\n' + FORM, ["Full name"]),
    ('- navigation:\n  - combobox "Language" [ref=e1]\n' + FORM, ["Full name"]),
    ('- navigation:\n  - menu "Jobs" [ref=e1]\n' + FORM, ["Full name"]),
    ('- banner:\n  - form "Search":\n    - textbox "Keywords" [ref=e1]\n' + FORM, ["Full name"]),
    (
        FORM + '- contentinfo:\n  - textbox "Email" [ref=e4]\n  - button "Subscribe"\n',
        ["Full name"],
    ),
    (FORM + '- contentinfo:\n  - checkbox "Job alerts" [ref=e4]\n', ["Full name"]),
    # kept: a field of the form, whatever its label or the part around it
    ('- form "Application":\n  - textbox "Search" [ref=e1]\n  - button "Submit"\n', ["Search"]),
    ('- searchbox "Location" [ref=e1]\n' + FORM, ["Location", "Full name"]),
    ('- textbox "Research experience" [ref=e1]\n' + FORM, ["Research experience", "Full name"]),
    ('- textbox "Searching since" [ref=e1]\n' + FORM, ["Searching since", "Full name"]),
    ('- textbox "Job search status" [ref=e1]\n' + FORM, ["Job search status", "Full name"]),
    ('- dialog "Apply":\n  - searchbox "Search school" [ref=e1]\n', ["Search school"]),
    # a part that holds the form's submit holds the form itself
    ('- banner:\n  - textbox "Email" [ref=e1]\n  - button "Submit application"\n', ["Email"]),
    ('- contentinfo:\n  - textbox "Email" [ref=e1]\n  - button "Apply"\n', ["Email"]),
    ('- search:\n  - searchbox "Search jobs" [ref=e1]\n  - button "Submit"\n', ["Search jobs"]),
    # a footer inside the form is the form's
    ('- form "Application":\n  - contentinfo:\n    - checkbox "I agree" [ref=e1]\n', ["I agree"]),
]


@pytest.mark.parametrize(("snapshot", "labels"), SITE_TABLE)
def test_the_sites_search_menus_and_footer_are_never_fields(snapshot, labels):
    assert fields_read(snapshot) == labels


def test_the_vie_panel_is_read_without_the_sites_search():
    async def go():
        page = Page(signed_in=True)
        adapter = Vie(BASE)
        assert await adapter.open(page, url("vie")) == ""
        found, code = await adapter.discover(page)
        assert code == ""
        assert [f.label for f in found.fields] == ["Message de motivation"]

    asyncio.run(go())
