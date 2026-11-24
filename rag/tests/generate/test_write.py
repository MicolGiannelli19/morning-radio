"""Contract tests: every `Writer` must pass these. Then what only the OpenAI one does.

Add a new writer to the fixture's params. The OpenAI one talks to a made-up server.
"""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from rag.generate.models import Draft, DraftItem, DraftSection
from rag.generate.write import FakeWriter, OpenAIWriter, Writer
from tests.generate.made_up import AS_OF, PROFILE, retrieved

TELEMEDICINE, PRICING = PROFILE.interests
SOURCES = [retrieved("a"), retrieved("b")]
WRITTEN = {
    "sections": [
        {
            "interest": TELEMEDICINE,
            "items": [{"text": "News.", "why_it_matters": "It pays.", "cites": [2, 1]}],
        }
    ]
}


def answer(content: dict[str, Any], status: str = "completed") -> httpx.Response:
    message = {
        "type": "message",
        "id": "msg_1",
        "role": "assistant",
        "status": status,
        "content": [content],
    }
    body = {
        "id": "resp_1",
        "object": "response",
        "created_at": 1746489600,
        "model": "gpt-5.6-luna",
        "status": status,
        "output": [message],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
    }
    return httpx.Response(200, json=body)


def said(text: str) -> httpx.Response:
    return answer({"type": "output_text", "text": text, "annotations": []})


def openai_writer(
    handle: Callable[[httpx.Request], httpx.Response],
) -> OpenAIWriter:
    return OpenAIWriter(
        api_key=SecretStr("made-up-key"),
        http_client=httpx.Client(transport=httpx.MockTransport(handle)),
    )


@pytest.fixture(params=["fake", "openai"])
def writer(request: pytest.FixtureRequest) -> Writer:
    if request.param == "fake":
        return FakeWriter()
    return openai_writer(lambda _: said(json.dumps(WRITTEN)))


def test_a_draft_cites_the_sources_by_position_under_the_interests(
    writer: Writer,
) -> None:
    draft = writer.write(PROFILE, SOURCES, as_of=AS_OF)

    items = [item for section in draft.sections for item in section.items]
    assert items
    assert {section.interest for section in draft.sections} <= {*PROFILE.interests}
    assert {cite for item in items for cite in item.cites} == {1, 2}


# The offline writer


def test_the_offline_writer_repeats_each_summary_under_its_first_interest() -> None:
    draft = FakeWriter().write(PROFILE, SOURCES, as_of=AS_OF)

    assert draft.sections == (
        DraftSection(
            interest=TELEMEDICINE,
            items=(
                DraftItem(text="Summary a", why_it_matters="", cites=(1,)),
                DraftItem(text="Summary b", why_it_matters="", cites=(2,)),
            ),
        ),
        DraftSection(interest=PRICING, items=()),
    )


# The OpenAI writer


def test_openai_is_asked_once_and_told_not_to_store_anything() -> None:
    asked: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return said(json.dumps(WRITTEN))

    draft = openai_writer(handle).write(PROFILE, SOURCES, as_of=AS_OF)

    [request] = asked
    body = json.loads(request.content)
    assert request.url == "https://api.openai.com/v1/responses"
    assert body["model"] == "gpt-5.6-luna"
    assert body["store"] is False
    assert body["text"]["format"]["type"] == "json_schema"
    assert body["text"]["format"]["strict"] is True
    assert draft == Draft(
        (DraftSection(TELEMEDICINE, (DraftItem("News.", "It pays.", (2, 1)),)),)
    )


def test_openai_is_shown_the_profile_and_the_sources_it_may_cite() -> None:
    shown: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        [_, user] = json.loads(request.content)["input"]
        shown.append(
            user["content"]
            if isinstance(user["content"], str)
            else user["content"][0]["text"]
        )
        return said(json.dumps(WRITTEN))

    openai_writer(handle).write(PROFILE, SOURCES, as_of=AS_OF)

    material = json.loads(shown[0])
    assert material["today"] == "2025-05-06"
    assert material["position"] == "Analyst"
    assert material["interests"] == [TELEMEDICINE, PRICING]
    assert material["sources"][1] == {
        "number": 2,
        "title": "Title b",
        "site": "example.com",
        "published": "2025-05-06",
        "found_for": [TELEMEDICINE],
        "summary": "Summary b",
        "text": ["b chunk 1"],
    }


@pytest.mark.parametrize(
    "reply",
    [
        said("Good morning!"),
        said('{"sections": [{"interest": "Telemedicine"}]}'),
        answer({"type": "refusal", "refusal": "I can't help with that."}),
    ],
    ids=["not JSON", "not the schema", "refused"],
)
def test_an_answer_that_is_not_a_draft_is_an_error(reply: httpx.Response) -> None:
    with pytest.raises(Exception):  # noqa: B017 - each kind has an error of its own.
        openai_writer(lambda _: reply).write(PROFILE, SOURCES, as_of=AS_OF)
