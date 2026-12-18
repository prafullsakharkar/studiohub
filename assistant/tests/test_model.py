from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from studiohub_assistant.config import Settings
from studiohub_assistant.model import (
    _HOLDS_TURN,
    AnswerCutOff,
    ModelBusy,
    ModelClient,
    ModelTimeout,
    ModelUnavailable,
    Queue,
    Reply,
)

ASK = [{"role": "user", "content": "a private question"}]


def lines(*parts: dict) -> str:
    return "\n".join(json.dumps(part) for part in parts) + "\n"


def say(text: str) -> dict:
    return {"message": {"content": text}, "done": False}


END = {"message": {"content": ""}, "done": True, "done_reason": "stop", "prompt_eval_count": 7, "eval_count": 2}


def client(handler, **settings) -> ModelClient:
    return ModelClient(Settings(**settings), transport=httpx.MockTransport(handler))


def answering(*parts: dict):
    return lambda request: httpx.Response(200, text=lines(*parts))


def test_the_answer_arrives_in_pieces_with_its_figures():
    async def run():
        reply = Reply()
        pieces = [piece async for piece in client(answering(say("Hel"), say("lo"), END)).stream(ASK, reply=reply)]
        return pieces, reply

    pieces, reply = asyncio.run(run())
    assert pieces == ["Hel", "lo"]
    assert (reply.text, reply.prompt_tokens, reply.answer_tokens) == ("Hello", 7, 2)
    assert reply.first_word_seconds is not None


def test_the_request_holds_the_schema_and_a_fixed_temperature():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content), path=request.url.path)
        return httpx.Response(200, text=lines(END))

    asyncio.run(client(handler, model="qwen3.5:9b").ask(ASK, schema={"type": "object"}))
    assert seen["path"] == "/api/chat"
    assert seen["format"] == {"type": "object"}
    assert seen["options"]["temperature"] == 0
    assert seen["model"] == "qwen3.5:9b"


@pytest.mark.parametrize(
    ("handler", "error"),
    [
        (lambda request: httpx.Response(500, text="a private question"), ModelUnavailable),
        (lambda request: httpx.Response(302, headers={"location": "https://ollama.com"}), ModelUnavailable),
        (lambda request: httpx.Response(503), ModelBusy),
        (lambda request: httpx.Response(200, text="not json\n"), ModelUnavailable),
        (answering(say("half an ans")), ModelUnavailable),
        (answering(say("x"), {"error": "a private question"}), ModelUnavailable),
        (answering(say("x"), {**END, "done_reason": "length"}), AnswerCutOff),
    ],
)
def test_a_failure_is_named_and_never_repeats_the_question(handler, error):
    with pytest.raises(error) as caught:
        asyncio.run(client(handler).ask(ASK))
    assert "private" not in str(caught.value)


def test_a_redirect_is_never_followed():
    asked = []

    def handler(request):
        asked.append(request.url.host)
        return httpx.Response(307, headers={"location": "https://ollama.com/api/chat"})

    with pytest.raises(ModelUnavailable):
        asyncio.run(client(handler).ask(ASK))
    assert asked == ["127.0.0.1"]


def test_a_silent_server_is_a_timeout():
    def handler(request):
        raise httpx.ReadTimeout("silent")

    with pytest.raises(ModelTimeout):
        asyncio.run(client(handler).ask(ASK))


class Slow(httpx.AsyncByteStream):
    """One word, then nothing; notes when the connection is closed."""

    def __init__(self) -> None:
        self.closed = False

    async def __aiter__(self):
        yield lines(say("one")).encode()
        await asyncio.sleep(30)

    async def aclose(self) -> None:
        self.closed = True


def test_an_answer_that_never_ends_is_cut_at_the_limit():
    body = Slow()
    with pytest.raises(ModelTimeout):
        asyncio.run(client(lambda request: httpx.Response(200, stream=body), total_timeout=0.05).ask(ASK))
    assert body.closed


def test_stopping_closes_the_connection_and_frees_the_turn():
    body = Slow()

    async def run():
        model = client(lambda request: httpx.Response(200, stream=body), max_waiting=0)
        answer = model.stream(ASK)
        assert await anext(answer) == "one"
        await answer.aclose()
        async with model._queue.turn():
            return True

    assert asyncio.run(run())
    assert body.closed


def test_a_slow_reader_does_not_use_up_the_models_time():
    async def run():
        model = client(answering(say("a"), END), total_timeout=0.2)
        async for _ in model.stream(ASK):
            with pytest.raises(TimeoutError):
                async with asyncio.timeout(0.1):
                    await asyncio.sleep(1)
        return True

    assert asyncio.run(run())


def test_people_beyond_the_queue_are_told_to_come_back():
    async def run():
        model = client(
            lambda request: httpx.Response(200, stream=Slow()), max_running=1, max_waiting=1, wait_timeout=0.1
        )
        first = model.stream(ASK)
        await anext(first)
        second = asyncio.create_task(model.ask(ASK))
        await asyncio.sleep(0.01)
        with pytest.raises(ModelBusy, match="too many"):
            await model.ask(ASK)
        with pytest.raises(ModelBusy, match="too long"):
            await second
        await first.aclose()
        assert model._queue.waiting == 0

    asyncio.run(run())


def test_those_who_wait_hear_how_many_are_ahead_each_time_it_changes():
    async def run(running):
        queue, heard, leave = Queue(running, 8, 5), {name: [] for name in "abcde"}, {}

        async def person(name):
            leave[name] = asyncio.Event()
            async with queue.turn(heard[name].append):
                await leave[name].wait()

        people = {}
        for name in "abcde":
            people[name] = asyncio.create_task(person(name))
            await asyncio.sleep(0)
        people["c"].cancel()  # closes the page while waiting
        await asyncio.sleep(0.01)
        for name in "abde":
            leave[name].set()
            await asyncio.sleep(0.01)
        await asyncio.gather(*(people[name] for name in "abde"))
        assert queue.waiting == 0 and queue._free == running
        return heard

    assert asyncio.run(run(1)) == {"a": [], "b": [1, 0], "c": [2], "d": [3, 2, 1, 0], "e": [4, 3, 2, 1, 0]}
    # Two at once: the first two wait for nobody.
    assert asyncio.run(run(2)) == {"a": [], "b": [], "c": [1], "d": [2, 1, 0], "e": [3, 2, 1, 0]}


def test_somebody_who_waited_too_long_lets_the_others_move_up():
    async def run():
        queue, heard = Queue(1, 8, 0.05), []
        async with queue.turn():
            with pytest.raises(ModelBusy, match="too long"):
                async with queue.turn(heard.append):
                    pass
            assert queue.waiting == 0
        async with queue.turn(heard.append):
            pass
        return heard

    assert asyncio.run(run()) == [1]


def test_a_question_that_asks_twice_waits_once():
    order = []

    def answer(request):
        order.append(json.loads(request.content)["messages"][0]["content"])
        return answering(say("a"), END)(request)

    async def run():
        model = client(answer, max_running=1, max_waiting=1)

        async def guided():
            async with model.turn():
                await model.ask([{"role": "user", "content": "first"}])
                await asyncio.sleep(0.02)  # meanwhile somebody else queues, and the queue is full
                await model.ask([{"role": "user", "content": "second"}])
            # The turn ended with the question: the same task would queue again.
            assert model._queue._slots.locked() and not _HOLDS_TURN.get()

        twice = asyncio.create_task(guided())
        await asyncio.sleep(0.01)
        other = asyncio.create_task(model.ask([{"role": "user", "content": "other"}]))
        await asyncio.sleep(0)
        with pytest.raises(ModelBusy):
            await model.ask([{"role": "user", "content": "one too many"}])
        await asyncio.gather(twice, other)
        assert model._queue.waiting == 0 and not model._queue._slots.locked()

    asyncio.run(run())
    assert order == ["first", "second", "other"]


def test_a_free_turn_is_taken_even_when_nobody_may_wait():
    reply = asyncio.run(client(answering(say("ok"), END), max_waiting=0).ask(ASK))
    assert reply.text == "ok"


def test_after_repeated_failures_the_server_is_left_alone_for_a_while():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(500) if calls <= 2 else httpx.Response(200, text=lines(say("ok"), END))

    async def run():
        model = client(handler, failures_before_pause=2, pause_seconds=0.05)
        for _ in range(3):
            with pytest.raises(ModelUnavailable):
                await model.ask(ASK)
        assert calls == 2
        await asyncio.sleep(0.06)
        return (await model.ask(ASK)).text

    assert asyncio.run(run()) == "ok"


def test_a_proxy_in_the_environment_is_not_used(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example.com:8080")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.example.com:8080")
    model = ModelClient(Settings())
    assert not model._http._mounts


@pytest.mark.parametrize(("installed", "expected"), [(["Qwen3.5:9B"], True), (["other:1b"], False), ([], False)])
def test_ready_only_with_the_model_installed(installed, expected):
    def handler(request):
        return httpx.Response(200, json={"models": [{"name": name} for name in installed]})

    assert asyncio.run(client(handler, model="qwen3.5:9b").ready()) is expected


def test_warming_up_waits_for_the_server_and_loads_the_model_as_a_question_would():
    asked = []

    def handler(request):
        asked.append(json.loads(request.content))
        if len(asked) == 1:
            raise httpx.ConnectError("not up yet")
        return httpx.Response(503 if len(asked) == 2 else 200, json={})

    async def run():
        model = client(handler, model="stand-in:1b", context_tokens=4096)
        await asyncio.wait_for(model.warm(again_after=0), 1)

    asyncio.run(run())
    assert len(asked) == 3
    assert asked[-1] == {"model": "stand-in:1b", "messages": [], "options": {"num_ctx": 4096}}
