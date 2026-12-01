"""A37 (issue #963): a signed out offer of a review only wizard asks the person to sign in, and
the site's own header, menus, footer and search are never fields of its application.

Production, 2026-12-01: three Business France VIE offers opened signed out; the wizard found no
panel, its fallback read the site's search box as the one field of the form and the card asked
the person to answer it. Invented pages only (hard rule 5)."""

import asyncio
import uuid

import pytest

from app.apply import answers, signin
from app.apply.ats import base, wizard
from app.apply.ats.google_careers import GoogleCareers
from app.apply.ats.vie import Vie
from app.apply.ats.workday import Workday
from app.apply.fallback import Generic as Fallback
from app.browser.handoff import Outcome
from tests.apply.a15_support import BASE, WizardForm, url
from tests.profile.conftest import full

HEADER_OUT = """- banner:
  - link "Invented VIE board" [ref=h1]
  - link "Se connecter" [ref=h2]
"""
HEADER_IN = """- banner:
  - link "Invented VIE board" [ref=h1]
  - link "Mon espace" [ref=h2]
"""
SEARCH = '- textbox "Search through site content" [ref=s1]\n'
FOOTER = '- contentinfo:\n  - link "Legal notice" [ref=f1]\n'
OFFER = """- main:
  - heading "Applied AI Engineer" [ref=o1]
  - paragraph: An invented offer of an invented company.
  - button "Postuler" [ref=o2]
"""
SIGNED_OUT = HEADER_OUT + SEARCH + OFFER + FOOTER


def context():
    return answers.Context(
        uuid.uuid4(),
        {k: full(k) for k in ("identity", "answers")},
        documents=answers.Documents("cv.pdf", "letter.pdf", "Own letter"),
    )


class Site(WizardForm):
    """The invented VIE site: signed out, the offer and the header's sign in; signed in, the
    panel between the site's header, search and footer. The sign in may end on the site's home."""

    HOME = BASE + "/forms/a15/home.html"

    def __init__(self, *, signed_in=False, **kwargs):
        super().__init__(kind="vie", **kwargs)
        self.signed_in = signed_in

    def render(self):
        if self.url == self.HOME:
            return HEADER_IN + '- heading "Welcome back" [ref=w1]\n'
        if not self.signed_in:
            return SIGNED_OUT
        return HEADER_IN + SEARCH + super().render() + "\n" + FOOTER


@pytest.mark.parametrize("adapter", [Vie, Workday, GoogleCareers])
def test_a_signed_out_page_with_no_application_is_a_wall(adapter):
    assert adapter(BASE).pending_at(base.parse_snapshot(SIGNED_OUT)) == "signin"


@pytest.mark.parametrize(
    "page",
    [
        # The sign in in the footer, or a "Log in" in a menu: still the site's only way in.
        SEARCH + OFFER + '- contentinfo:\n  - link "Connexion" [ref=f1]\n',
        '- navigation:\n  - button "Log in" [ref=n1]\n' + OFFER,
        # A search landmark and a search box are no fields either.
        HEADER_OUT + '- search:\n  - textbox "Mots clés" [ref=s1]\n' + OFFER,
        HEADER_OUT + '- searchbox "Rechercher une offre" [ref=s1]\n' + OFFER,
    ],
)
def test_the_wall_reads_the_sign_in_anywhere_and_no_site_search(page):
    assert Vie(BASE).pending_at(base.parse_snapshot(page)) == "signin"


@pytest.mark.parametrize(
    "page",
    [
        # Signed in: the panel is shown, the header offers no sign in.
        HEADER_IN + SEARCH + OFFER + FOOTER,
        # The panel shown, whatever the header says (A15's rule for a header's sign in).
        HEADER_OUT + '- form "Application" [ref=p1]:\n  - textbox "First name" [ref=p2]\n',
        # A field of a form on the page: the form's own rules read it, not this one.
        HEADER_OUT + '- main:\n  - textbox "First name" [ref=p2]\n',
    ],
)
def test_a_page_with_an_application_or_no_sign_in_is_no_wall(page):
    assert Vie(BASE).pending_at(base.parse_snapshot(page)) == ""


@pytest.mark.parametrize(
    "name",
    ["Search through site content", "Search jobs", "Rechercher", "Suche", "Buscar empleo"],
)
def test_the_sites_search_is_never_a_field(name):
    page = (
        HEADER_IN
        + f'- textbox "{name}" [ref=s1]\n- navigation:\n  - combobox "Language" [ref=n1]\n'
        + '- main:\n  - textbox "Motivation message" [ref=m1]\n  - button "Postuler" [ref=m2]\n'
        + '- contentinfo:\n  - textbox "Newsletter e-mail" [ref=f1]\n'
    )
    root = base.parse_snapshot(page)
    labels = [f.label for f in base.discover_fields(wizard.content(root), frozenset()).fields]
    assert labels == ["Motivation message"]
    # The page itself is left as it was: the copy holds the refs of the page.
    assert len(base.discover_fields(root, frozenset()).fields) == 4


@pytest.mark.parametrize("name", ["Searching since", "Research area", "Recherche d'emploi"])
def test_a_field_named_near_search_stays_a_field(name):
    root = base.parse_snapshot(f'- main:\n  - textbox "{name}" [ref=m1]\n')
    assert [f.label for f in base.discover_fields(wizard.content(root), frozenset()).fields] == [
        name
    ]


def test_the_fallback_of_a_wizard_reads_no_site_search_and_a_generic_one_is_unchanged():
    async def go():
        form = Site()
        form.url = url("vie")
        page = HEADER_IN + SEARCH + '- main:\n  - textbox "Motivation message" [ref=m1]\n'

        async def snapshot():
            return {"ok": True, "url": form.url, "snapshot": page}

        form.snapshot = snapshot
        known, _ = await Fallback(BASE, known=Vie(BASE)).read(form)
        plain, _ = await Fallback(BASE).read(form)
        assert [f.label for f in known.fields] == ["Motivation message"]
        assert [f.label for f in plain.fields] == [
            "Search through site content",
            "Motivation message",
        ]

    asyncio.run(go())


def test_the_signed_out_offer_ends_needs_person_signin_and_nothing_is_typed():
    async def go():
        site = Site()
        adapter = Vie(BASE)
        tools = signin.Tools(site, url("vie"), adapter=adapter)  # nobody to ask: the later hand off
        assert await adapter.open(tools, url("vie")) == ""
        report = await adapter.fill_form(tools, context())
        assert (report.stopped, report.needs_person) == ("needs_person", "signin")
        assert not report.outcomes
        assert not site.acted()
        assert tools.outcome == Outcome("nobody_watching")

    asyncio.run(go())


@pytest.mark.parametrize("home", [False, True])
def test_signed_in_in_the_live_view_the_run_reaches_the_panel(home):
    async def go():
        site = Site()
        asked = []

        async def ask(tools, host, reason):
            asked.append(host)
            site.signed_in = True
            if home:
                site.url = Site.HOME  # the site's sign in ends on its own home
            return Outcome("signed_in")

        adapter = Vie(BASE)
        tools = signin.Tools(site, url("vie"), request=ask, adapter=adapter)
        assert await adapter.open(tools, url("vie")) == ""
        report = await adapter.fill_form(tools, context())
        assert asked == ["atsforms"]
        assert not report.stopped
        assert report.designated == "Submit application"
        labels = [o.field.label for o in report.outcomes]
        assert "Search through site content" not in labels
        assert "Motivation message" in labels
        assert all(o.filled.status == "filled" for o in report.outcomes)
        assert not site.gate_clicks
        assert site.url == url("vie")

    asyncio.run(go())


def test_the_signed_in_offer_fills_its_panel_only():
    async def go():
        site = Site(signed_in=True)
        adapter = Vie(BASE)
        assert await adapter.open(site, url("vie")) == ""
        report = await adapter.fill_form(site, context())
        assert not report.stopped
        assert report.designated == "Submit application"
        assert not any("search" in base.fold(o.field.label) for o in report.outcomes)
        typed = [args.get("element") for call, args in site.calls if call == "type"]
        assert "Search through site content" not in typed

    asyncio.run(go())


FORM_FIELDS = [
    "Search for your school",
    "Search for a school",
    "Rechercher votre établissement",
    "Search",
    "Search skills",
    "Cerca la tua città",
]


@pytest.mark.parametrize("container", ['form "My Information"', 'dialog "Add education"'])
@pytest.mark.parametrize("role", ["combobox", "textbox", "searchbox"])
@pytest.mark.parametrize("name", FORM_FIELDS)
def test_a_search_named_field_of_a_form_or_dialog_is_a_field(container, role, name):
    page = (
        f'- main:\n  - {container}:\n    - textbox "Full name" [ref=a1]\n'
        f'    - {role} "{name}" [ref=a2]\n    - button "Next" [ref=a3]\n'
    )
    labels = [
        f.label
        for f in base.discover_fields(wizard.content(base.parse_snapshot(page)), frozenset()).fields
    ]
    assert labels == ["Full name", name]


@pytest.mark.parametrize("name", FORM_FIELDS)
@pytest.mark.parametrize("role", ["combobox", "textbox", "searchbox"])
def test_a_site_search_box_outside_any_form_is_dropped(role, name):
    page = f'- main:\n  - {role} "{name}" [ref=s1]\n  - textbox "Motivation" [ref=m1]\n'
    labels = [
        f.label
        for f in base.discover_fields(wizard.content(base.parse_snapshot(page)), frozenset()).fields
    ]
    assert labels == ["Motivation"]


@pytest.mark.parametrize("name", FORM_FIELDS)
def test_a_form_page_with_a_header_sign_in_is_not_signed_out(name):
    page = (
        HEADER_OUT
        + '- main:\n  - form "Profile":\n'
        + f'    - combobox "{name}" [ref=a2]\n    - button "Next" [ref=a3]\n'
    )
    assert Vie(BASE).pending_at(base.parse_snapshot(page)) == ""
