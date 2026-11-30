"""B35 on real Chromium in the browser container: a website search reads a results list that grows
as it scrolls (tests/browser_pages/b35/results.html) without a close for memory, under the
container's limit and its 90 % guard as compose.yml sets them (2048m).

The page holds its own weight (900 MiB, the application's state), then loads 25 results each time
the list reaches its end, reading by script three answers of about 0.5 MB a result and keeping
none of them: it never loads a new document. Before B35 the renderer kept every answer twice
until the tab closed (Playwright's CDP session and browserd's own, `actions.Tab._watch`), and
their garbage until its heap neared the machine's memory, so the guard closed the tab after a few
scrolls, opened it again blank, and the search started over. Since B35 browserd's session keeps
no answer (`actions.NO_BODIES`) and the guard collects every tab's garbage before it closes one
(`chromium.collect_garbage`): the search reads 375 results and their links, no tab closed.

Needs an existing BROWSER_TEST_IMAGE; never builds or pulls one."""

import json
import os
import uuid

import pytest

from tests.browser.test_b5_container import Lease
from tests.browser.test_browser_container import ROOT, Stack

pytestmark = pytest.mark.docker
PAGE = "http://pages:8080/b35/results.html?weight=900"
SCROLLS = 14
LINKS_JS = "() => [...document.querySelectorAll('#results a')].map(a => a.href)"
MEMORY_PY = "import json; from browserd import chromium; print(json.dumps(chromium.memory()))"


@pytest.fixture(scope="module")
def b35(tmp_path_factory):
    image = os.environ.get("BROWSER_TEST_IMAGE")
    assert image, "Provide an existing BROWSER_TEST_IMAGE, this test never builds or pulls."
    override = tmp_path_factory.mktemp("b35") / "b35.yml"
    mounted = {"volumes": [f"{ROOT}/browser/browserd:/opt/browserd/browserd:ro"]}
    override.write_text(json.dumps({"services": {"browser": {"pull_policy": "never", **mounted}}}))
    stack = Stack("b35-native-" + uuid.uuid4().hex[:8], image)
    stack.redactions = [stack.secret]
    stack.compose[8:8] = ["-f", str(override)]
    try:
        stack.run("up", "-d", "--wait", "--wait-timeout", "120", "--no-build", "--pull", "never")
        yield stack
    finally:
        stack.run("down", "-v", "--remove-orphans", "--timeout", "0", check=False)


class Search:
    """A sweep lease's discovery: every call carries the api's marker and scope (B20)."""

    def __init__(self, stack: Stack, start: str) -> None:
        self.lease = Lease(stack, "sweep", hosts=["pages"])
        stack.redactions.append(self.lease.token)
        self.marker = {"_discovery": "native_get", "_discovery_scope": {"start": start}}

    def __call__(self, name: str, **args):
        answer = self.lease.tool(name, **args, **self.marker)
        assert "tab_closed" not in answer, (name, answer)
        return answer


def working_set_mib(stack: Stack) -> int:
    used, limit = json.loads(stack.python(MEMORY_PY))
    assert limit == 2048 << 20, "the container's limit as compose.yml sets it"
    return used >> 20


def browser_log(stack: Stack) -> str:
    return stack.run("logs", "--no-color", "browser")


def test_a_results_list_that_grows_is_read_without_a_close_for_memory(b35: Stack) -> None:
    search = Search(b35, PAGE)
    figures = []
    try:
        assert search("browser_navigate", url=PAGE)["ok"]
        assert search("browser_wait_for", text="Showing 25 results")["ok"]
        figures.append(working_set_mib(b35))
        for shown in range(50, 25 * (SCROLLS + 2), 25):
            moved = search("browser_scroll", dy=20_000)
            assert moved["ok"], (shown, moved, figures)
            waited = search("browser_wait_for", text=f"Showing {shown} results")
            assert waited["ok"], (shown, waited, figures)
            figures.append(working_set_mib(b35))
        links = json.loads(search("browser_evaluate", function=LINKS_JS)["result"])
        assert len(set(links)) == 25 * (SCROLLS + 1)
        lease = b35.current()["lease"]
        assert lease is not None, "the lease ended"
        assert [e for e in lease["events"] if e.get("event") == "tab_closed"] == []
        log = browser_log(b35)
        assert "rule=tab_closed_memory" not in log
        print(
            "B35 working set MiB after each page of results:",
            figures,
            "collections that spared the tab:",
            log.count("rule=memory_relieved"),
        )
    finally:
        b35.release_left()
