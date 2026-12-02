"""A37 on real Chromium in the browser container: the invented VIE offer pages of
tests/browser_pages/a37/, read through browserd's snapshot as the apply fill reads them.

- Signed out: the offer, the site's header with its sign in, its search box and its footer, no
  candidate panel: the review only wizards read a sign in wall (`needs_person: signin`), and the
  site's search is no field.
- Signed in: the candidate panel is the application; the site's header, search and footer are
  never fields of it, neither for the wizard nor for its fallback.

Needs an existing BROWSER_TEST_IMAGE; never builds or pulls one."""

import pytest

from app.apply.ats import base, wizard
from app.apply.ats.google_careers import GoogleCareers
from app.apply.ats.vie import Vie
from app.apply.ats.workday import Workday
from tests.browser.test_a35_native import a35  # noqa: F401 (A35's stack, the pages server)
from tests.browser.test_b5_container import Lease

pytestmark = pytest.mark.docker
PAGES = "http://pages:8080/a37/"


def page(stack, name: str) -> base.Node:
    lease = Lease(stack, "apply_fill")
    stack.redactions += [lease.token]
    assert lease.tool("browser_navigate", url=PAGES + name)["ok"]
    return base.parse_snapshot(lease.snapshot())


@pytest.mark.parametrize("adapter", [Vie, Workday, GoogleCareers])
def test_the_signed_out_offer_is_a_sign_in_wall(a35, adapter):  # noqa: F811
    root = page(a35, "vie-signed-out.html")
    assert adapter("http://atsforms:8080").pending_at(root) == "signin"
    assert not base.discover_fields(wizard.content(root), frozenset()).fields


def test_the_signed_in_offer_shows_its_panel_and_no_site_field(a35):  # noqa: F811
    root = page(a35, "vie-signed-in.html")
    vie = Vie("http://atsforms:8080")
    assert vie.pending_at(root) == ""
    panel = vie.scope(root)
    assert panel is not None
    fields = base.discover_fields(panel, vie.submit_names).fields
    labels = [base.fold(f.label) for f in fields]
    assert "message de motivation" in labels
    assert not any("search" in label or "newsletter" in label for label in labels)
    page_labels = [
        base.fold(f.label)
        for f in base.discover_fields(wizard.content(root), vie.submit_names).fields
    ]
    assert not any("search" in label or "newsletter" in label for label in page_labels)
