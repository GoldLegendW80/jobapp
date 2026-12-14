"""Discover orders by the combined score its dial shows (owner, 2026-12-14, "que par le score
combiné"): the blend of a rated posting, the fit of an unrated one; the threshold stays on the fit
and a posting closing soon still comes first."""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.jobs import notices
from tests.identity.api_helpers import Api, Clock
from tests.jobs.sweep_helpers import set_profile
from tests.opportunities.conftest import (
    Person,
    add_posting,
    deck_ids,
    deck_search,
    get_deck,
    walk,
)


def rated(career: int, culture: int) -> dict[str, Any]:
    return {"career": career, "culture": culture, "strengths": [], "gaps": []}


def _deck(factory: sessionmaker[Session], owner: Person) -> list[str]:
    """Postings whose fit order and combined order disagree, in the combined order."""
    names = [
        ("rated-blend-85", 80, rated(85, 90)),  # 32 + 25.5 + 27 = 84.5, 85
        ("plain-82", 82, None),
        ("rated-blend-80", 72, rated(85, 85)),  # 28.8 + 25.5 + 25.5 = 79.8, 80
        ("plain-75", 75, None),
        ("rated-fit-95-blend-50", 95, rated(20, 20)),  # 38 + 6 + 6 = 50
    ]
    ids = {
        name: str(add_posting(factory, owner, fit=fit, match=match)) for name, fit, match in names
    }
    set_profile(factory, owner.user_id, deck_search(min_fit=40))
    return [ids[name] for name, _, _ in names]


def test_discover_orders_by_the_combined_score(
    api: Api, person_a: Person, factory: sessionmaker[Session]
) -> None:
    expected = _deck(factory, person_a)
    body = get_deck(api, person_a).json()
    assert [card["id"] for card in body["cards"]] == expected
    assert [card["blend"] for card in body["cards"]] == [85, None, 80, None, 50]


@pytest.mark.parametrize("limit", [1, 2])
def test_a_walk_in_small_pages_keeps_the_combined_order(
    api: Api, person_a: Person, factory: sessionmaker[Session], limit: int
) -> None:
    expected = _deck(factory, person_a)
    pages = walk(api, person_a, limit=limit)
    assert all(len(page) <= limit for page in pages)
    assert [i for page in pages for i in page] == expected


def test_the_threshold_stays_on_the_fit_and_closing_soon_stays_first(
    api: Api, person_a: Person, factory: sessionmaker[Session], clock: Clock
) -> None:
    today = notices.today_of(clock())
    high_fit_low_blend = str(add_posting(factory, person_a, fit=95, match=rated(0, 0)))  # 38
    high_blend_low_fit = str(add_posting(factory, person_a, fit=60, match=rated(100, 100)))  # 84
    soon = str(add_posting(factory, person_a, fit=70, closes_on=today + timedelta(days=2)))
    plain = str(add_posting(factory, person_a, fit=90))
    set_profile(factory, person_a.user_id, deck_search(min_fit=65))
    assert deck_ids(api, person_a) == [soon, plain, high_fit_low_blend]
    assert high_blend_low_fit not in deck_ids(api, person_a)
