"""A17: Claude Haiku 5.5 is every agent's default model, on a subscription and on an API key, and
the Agents tab may still set Opus or Sonnet (owner, 2026-12-26, issue #1035)."""

import importlib

import pytest
from pydantic import ValidationError

import app.main  # noqa: F401  (registers every agent of every module, as the api does)
from app.agents import definitions, overrides, sdk_options
from app.agents.models import CredentialKind
from app.ingestion import plan

HAIKU = "claude-haiku-5-5"
# Every constant of the code that names a model an agent runs on.
CONSTANTS = (
    ("app.agents.definitions", "DEFAULT_MODEL"),
    ("app.agents.token_check", "MODEL"),
    ("app.apply.agents", "MODEL"),
    ("app.apply.agents", "MODEL_API_KEY"),
    ("app.apply.applier", "MODEL"),
    ("app.apply.followup_agent", "MODEL"),
    ("app.apply.followup_agent", "MODEL_API_KEY"),
    ("app.apply.form_agent", "MODEL_API_KEY"),
    ("app.apply.model_check", "MODEL_API_KEY"),
    ("app.browser.finder", "MODEL"),
    ("app.browser.finder", "MODEL_API_KEY"),
    ("app.documents.chat", "MODEL"),
    ("app.documents.chat", "MODEL_API_KEY"),
    ("app.documents.estimate", "MODEL"),
    ("app.documents.estimate", "MODEL_API_KEY"),
    ("app.documents.offer_notes", "MODEL"),
    ("app.documents.offer_notes", "MODEL_API_KEY"),
    ("app.documents.panel", "MODEL"),
    ("app.documents.writer_base", "MODEL"),
    ("app.documents.writer_base", "MODEL_API_KEY"),
    ("app.documents.writer_cv", "MODEL"),
    ("app.documents.writer_cv", "MODEL_API_KEY"),
    ("app.documents.writer_design", "MODEL"),
    ("app.documents.writer_design", "MODEL_API_KEY"),
    ("app.ingestion.agents", "EXTRACT_MODEL"),
    ("app.ingestion.agents", "EXTRACT_MODEL_API_KEY"),
    ("app.ingestion.plan", "MODEL"),
    ("app.jobs.assess", "MODEL_API_KEY"),
    ("app.jobs.reader", "MODEL"),
    ("app.profile.about", "MODEL_API_KEY"),
    ("app.profile.titles", "MODEL_API_KEY"),
)


@pytest.mark.parametrize(("module", "name"), CONSTANTS)
def test_every_model_constant_is_haiku(module: str, name: str) -> None:
    assert getattr(importlib.import_module(module), name) == HAIKU


def test_ingestion_runs_on_haiku_on_both_kinds_of_credential() -> None:
    assert {CredentialKind.anthropic_api_key.value: HAIKU} == plan.MODEL_BY_CREDENTIAL
    assert plan.models() == frozenset({HAIKU})
    for kind in (None, *CredentialKind):
        assert plan.model_for(kind) == HAIKU


def test_every_registered_agent_runs_on_haiku_on_every_credential() -> None:
    assert len(definitions.AGENTS) > 20
    for agent in definitions.AGENTS.values():
        assert agent.model == HAIKU, agent.name
        assert set((agent.model_by_credential or {}).values()) <= {HAIKU}, agent.name
        for kind in CredentialKind:
            assert agent.model_for(kind) == HAIKU, agent.name


def test_every_agent_s_request_settings_are_ones_haiku_takes() -> None:
    """Adaptive thinking for all, an effort from low to max, and nothing else the runner sets
    that Haiku 5.5 refuses (no sampling parameter, no forced tool choice)."""
    fixed = sdk_options.fixed()
    assert fixed["thinking"] == {"type": "adaptive"}
    assert not {"temperature", "top_p", "top_k", "tool_choice"} & set(fixed)
    for agent in definitions.AGENTS.values():
        assert agent.effort in definitions.EFFORTS, agent.name


def test_the_agents_tab_offers_haiku_first_then_opus_and_sonnet() -> None:
    assert definitions.MODELS == (HAIKU, "claude-opus-5-5", "claude-sonnet-5-5")


@pytest.mark.parametrize("model", ["claude-haiku-5-5", "claude-opus-5-5", "claude-sonnet-5-5"])
def test_an_override_takes_each_offered_model(model: str) -> None:
    changes = overrides.Changes(
        model=model, model_by_credential={CredentialKind.anthropic_api_key: model}
    )
    assert changes.model == model
    assert changes.model_by_credential == {CredentialKind.anthropic_api_key: model}


@pytest.mark.parametrize(
    "model", ["claude-haiku-5-6", "claude-haiku", "haiku", "claude-3-5-haiku", "", "gpt-x"]
)
def test_an_override_refuses_any_other_model(model: str) -> None:
    with pytest.raises(ValidationError, match="must be one of claude-haiku-5-5"):
        overrides.Changes(model=model)
    with pytest.raises(ValidationError, match="must be one of claude-haiku-5-5"):
        overrides.Changes(model_by_credential={CredentialKind.anthropic_api_key: model})
