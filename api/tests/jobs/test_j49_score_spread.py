"""The keyword fit needs evidence to reach the top (scoring.EVIDENCE_PRIOR).

On the invented corpus of j49_corpus.py: with the engine's ratio (`prior=0`) every posting that
names only have terms is 100; with the prior a posting naming a few lands in the 60s to 80s (one
naming a single term once lower), only the dense ones with no gap reach 95, and none is 100,
with the bonus too: its points are a share of the room left above the fit. The distribution
before and after is printed for the pull request."""

from collections import Counter

import pytest

from app.jobs import scoring
from app.profile.schemas import SearchSection
from tests.jobs.j49_corpus import CORPUS, SKILLS


def fits(prior: float) -> list[tuple[str, int]]:
    return [
        (kind, scoring.score(text, SKILLS, title=title, prior=prior).fit)
        for kind, title, text in CORPUS
    ]


def bands(scored: list[tuple[str, int]]) -> dict[str, int]:
    counted = Counter(
        "100" if fit == 100 else "90-99" if fit >= 90 else "70-89" if fit >= 70 else "under 70"
        for _, fit in scored
    )
    return {band: counted[band] for band in ("100", "90-99", "70-89", "under 70")}


def test_the_engine_ratio_saturates_and_the_prior_spreads_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    before, after = fits(0), fits(scoring.EVIDENCE_PRIOR)
    assert sum(fit == 100 for _, fit in before) == 13
    assert all(fit == 100 for kind, fit in before if kind in ("few", "some", "dense"))
    assert all(fit < 100 for _, fit in after)
    by_kind: dict[str, list[int]] = {}
    for kind, fit in after:
        by_kind.setdefault(kind, []).append(fit)
    assert all(fit >= 95 for fit in by_kind["dense"])
    assert all(fit < 95 for kind, fit in after if kind != "dense")
    assert all(80 <= fit < 95 for fit in by_kind["some"])
    assert all(50 <= fit < 90 for fit in by_kind["few"])
    assert sum(60 <= fit < 90 for fit in by_kind["few"]) == 4  # the 2 naming one term once: 50
    assert all(fit < 80 for fit in by_kind["gaps"] + by_kind["off"])
    with capsys.disabled():
        print(f"\n  j49 before (prior 0): {bands(before)} {sorted(f for _, f in before)}")
        print(f"  j49 after (prior {scoring.EVIDENCE_PRIOR}): {bands(after)}")
        print(f"  j49 after: {sorted(f for _, f in after)}")
        for threshold in (70, 80):
            print(
                f"  j49 at {threshold} or more: {sum(f >= threshold for _, f in before)} before, "
                f"{sum(f >= threshold for _, f in after)} after, of {len(after)}"
            )


@pytest.mark.parametrize(
    ("text", "engine", "shrunk"),
    [
        ("We write Python.", 100, 33),  # weight 1: 100 x 1 / 3
        ("Python. Requirements: Python.", 100, 67),  # 2 in the text + 2 x 1 in the part: 4 / 6
        ("Python and PyTorch.", 25, 12),  # credit 1 - 0.5 over 2, then over 4 (12.5 to even)
        ("Spark only.", 50, 17),  # adjacent: 0.5 over 1, then over 3
        ("PyTorch.", 0, 0),  # a negative ratio is clamped to 0 either way
        ("Nothing of the profile.", 0, 0),
    ],
)
def test_prior_zero_is_the_engine_ratio_and_the_prior_shrinks_it(
    text: str, engine: int, shrunk: int
) -> None:
    assert scoring.score(text, SKILLS, prior=0).fit == engine
    assert scoring.score(text, SKILLS).fit == shrunk


def test_more_evidence_of_have_terms_never_lowers_the_fit() -> None:
    terms = ["Python", "Docker", "Postgres", "React", "GraphQL", "pytest", "agents"]
    last = 0
    for count in range(1, len(terms) + 1):
        text = "Requirements: " + ", ".join(terms[:count]) + "."
        fit = scoring.score(text, SKILLS).fit
        assert fit >= last, (count, fit)
        last = fit
    assert last >= 90


def test_the_bonus_stays_within_the_clamp() -> None:
    search = SearchSection.model_validate({"seniority": ["senior"], "company_types": ["startup"]})
    text = CORPUS[10][2] + "\nA startup."
    plain = scoring.score(text, SKILLS, title="Senior AI Engineer")
    with_bonus = scoring.score(text, SKILLS, title="Senior AI Engineer", search=search)
    assert with_bonus.bonus.points == 7
    assert plain.fit <= with_bonus.fit == scoring.with_bonus(plain.fit, 7) < 100
    few = scoring.score(CORPUS[0][2], SKILLS, title="Senior Backend Developer", search=search)
    few_plain = scoring.score(CORPUS[0][2], SKILLS).fit
    assert few_plain < few.fit == scoring.with_bonus(few_plain, 3)
    # The engine's formula (`prior=0`) added the points flat.
    flat = scoring.score(text, SKILLS, title="Senior AI Engineer", search=search, prior=0)
    assert flat.fit == min(100, scoring.score(text, SKILLS, prior=0).fit + 7)


@pytest.mark.parametrize(
    ("fit", "points", "raised"),
    [
        (60, 10, 64),  # 10 % of the 40 left
        (90, 10, 91),
        (90, 7, 91),  # 0.7 rounds to 1
        (95, 10, 95),  # 0.5 rounds to the even 0
        (99, 10, 99),
        (100, 10, 100),
        (0, 3, 3),
        (-20, 10, -10),  # below 0 the room is 100: the clamp after it gives 0
        (70, 0, 70),
    ],
)
def test_the_bonus_is_a_share_of_the_room_left(fit: int, points: int, raised: int) -> None:
    assert scoring.with_bonus(fit, points) == raised


def test_no_fit_under_100_reaches_100_with_the_full_bonus() -> None:
    assert all(scoring.with_bonus(fit, scoring.BONUS_CAP) < 100 for fit in range(-100, 100))


def test_the_corpus_with_the_full_bonus_has_no_100(capsys: pytest.CaptureFixture[str]) -> None:
    """The worst case of the bonus: every posting of the corpus earning all three parts."""
    plain = fits(scoring.EVIDENCE_PRIOR)
    raised = [(kind, scoring.with_bonus(fit, scoring.BONUS_CAP)) for kind, fit in plain]
    flat = [(kind, min(100, fit + scoring.BONUS_CAP)) for kind, fit in plain]
    assert sum(fit == 100 for _, fit in raised) == 0
    assert sum(fit == 100 for _, fit in flat) == 4  # had the points stayed flat
    with capsys.disabled():
        for name, scored in (("flat", flat), ("share of the room", raised)):
            at_100 = sum(f == 100 for _, f in scored)
            at_95 = sum(f >= 95 for _, f in scored)
            print(
                f"\n  j49 bonus 10 {name}: {at_100} at 100, {at_95} at 95 or more, {bands(scored)}"
            )
            print(f"  j49 bonus 10 {name}: {sorted(f for _, f in scored)}")


def test_the_version_names_the_formula() -> None:
    """A change of EVIDENCE_PRIOR or of the ratio must raise SCORING_VERSION (rescore.py scores
    the stored fits again once per version); this pins the pair."""
    assert (scoring.EVIDENCE_PRIOR, scoring.SCORING_VERSION) == (2.0, 2)
