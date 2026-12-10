"""Ollama のストリームの読み取り(002 の C1、contracts/llm.md)。

実際の Ollama には接続せず、httpx の MockTransport で記録した形の応答を返す。
"""

import json
from collections.abc import Callable

import httpx
import pytest

from app.chat import llm
from app.chat.llm import LlmUnavailable, OllamaChatModel

MESSAGES = [{"role": "user", "content": "こんにちは"}]


def ollama_lines(*texts: str, done: bool = True) -> bytes:
    lines = [
        json.dumps({"model": "qwen3:8b", "message": {"role": "assistant", "content": t}})
        for t in texts
    ]
    if done:
        lines.append(json.dumps({"model": "qwen3:8b", "message": {"content": ""}, "done": True}))
    return ("\n".join(lines) + "\n").encode()


def use_transport(
    monkeypatch: pytest.MonkeyPatch, handler: Callable[[httpx.Request], httpx.Response]
) -> list[httpx.Request]:
    requests: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    original = httpx.Client

    def client(*args, **kwargs):
        return original(*args, transport=httpx.MockTransport(record), **kwargs)

    monkeypatch.setattr(llm.httpx, "Client", client)
    return requests


def read(model: OllamaChatModel) -> list[str]:
    return list(model.stream(MESSAGES))


def test_reads_content_until_done(monkeypatch: pytest.MonkeyPatch) -> None:
    requests = use_transport(
        monkeypatch, lambda _: httpx.Response(200, content=ollama_lines("そうなん", "ですね"))
    )

    assert read(OllamaChatModel("http://ai:11434", "qwen3:8b")) == ["そうなん", "ですね"]

    body = json.loads(requests[0].content)
    assert str(requests[0].url) == "http://ai:11434/api/chat"
    assert body["stream"] is True
    assert body["think"] is False
    assert body["keep_alive"] == -1
    assert body["options"] == {"num_predict": 160}
    assert "format" not in body
    assert body["messages"] == MESSAGES


def test_lines_split_across_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    data = ollama_lines("あいう", "えお")

    def chunks():
        # 1行を途中で分けて届ける
        for i in range(0, len(data), 7):
            yield data[i : i + 7]

    use_transport(monkeypatch, lambda _: httpx.Response(200, content=chunks()))

    assert "".join(read(OllamaChatModel("http://ai:11434", "m"))) == "あいうえお"


def test_stream_ending_before_done(monkeypatch: pytest.MonkeyPatch) -> None:
    use_transport(
        monkeypatch, lambda _: httpx.Response(200, content=ollama_lines("とちゅう", done=False))
    )
    received: list[str] = []

    with pytest.raises(LlmUnavailable):
        for text in OllamaChatModel("http://ai:11434", "m").stream(MESSAGES):
            received.append(text)
    assert received == ["とちゅう"]


def test_empty_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    use_transport(monkeypatch, lambda _: httpx.Response(200, content=b""))

    with pytest.raises(LlmUnavailable):
        read(OllamaChatModel("http://ai:11434", "m"))


def test_error_status(monkeypatch: pytest.MonkeyPatch) -> None:
    use_transport(monkeypatch, lambda _: httpx.Response(500, content=b"{}"))

    with pytest.raises(LlmUnavailable):
        read(OllamaChatModel("http://ai:11434", "m"))


def test_error_line(monkeypatch: pytest.MonkeyPatch) -> None:
    use_transport(
        monkeypatch, lambda _: httpx.Response(200, content=b'{"error": "model not found"}\n')
    )

    with pytest.raises(LlmUnavailable):
        read(OllamaChatModel("http://ai:11434", "m"))


def test_connection_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    use_transport(monkeypatch, refuse)

    with pytest.raises(LlmUnavailable):
        read(OllamaChatModel("http://ai:11434", "m"))
