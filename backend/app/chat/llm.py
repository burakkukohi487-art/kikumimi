"""返事を作る推論の呼び出し(specs/002-ai-chat の C1、C11、contracts/llm.md)。

推論の呼び出しを `ChatModel` の小さなインターフェースにし、推論用の PC の Ollama と、
決まった返事を返す fake を切り替えられるようにする。自動試験と、推論用の PC がない場での
画面の確認で、毎回同じ結果を得るためである。
"""

import json
import logging
import time
from collections.abc import Iterator
from typing import Literal, Protocol, TypedDict

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

# 返事の長さの基準(FR-010)はプロンプトで守らせる。これは、指示を守らずに話し続けたときに
# 推論の枠を占有し続けないための上限である
NUM_PREDICT = 160

# 推論用の PC が止まっているときはすぐに案内したいので、接続は短く待つ。読み取りは、
# 混雑して Ollama の中で待たされる時間も含むので長めにする
TIMEOUT = httpx.Timeout(60.0, connect=5.0)


class ChatTurn(TypedDict):
    """推論に渡す1つの発言。`role` は Ollama の `/api/chat` の値。"""

    role: Literal["system", "user", "assistant"]
    content: str


class LlmUnavailable(Exception):
    """推論で返事を作れなかった(つながらない、時間切れ、途中で切れた)。"""


class ChatModel(Protocol):
    """返事を作る推論。"""

    def stream(self, messages: list[ChatTurn]) -> Iterator[str]:
        """返事を、できあがった部分から順に返す。

        Args:
            messages: システムプロンプト、履歴、今回の発言。

        Yields:
            返事の続きの文字列。

        Raises:
            LlmUnavailable: 返事を作れなかった。途中まで返した後に送ることもある。
        """
        ...


class OllamaChatModel:
    """推論用の PC の Ollama で返事を作る。"""

    def __init__(self, base_url: str, model: str) -> None:
        """作る。

        Args:
            base_url: Ollama の URL。
            model: モデル名。
        """
        self._url = f"{base_url}/api/chat"
        self._model = model

    def stream(self, messages: list[ChatTurn]) -> Iterator[str]:
        """Ollama の `/api/chat` をストリーミングで呼び、返事の続きを順に返す。

        Args:
            messages: システムプロンプト、履歴、今回の発言。

        Yields:
            返事の続きの文字列。

        Raises:
            LlmUnavailable: つながらない、時間切れ、エラーの応答、`done` の前に終わった。
        """
        payload = {
            "model": self._model,
            "messages": messages,
            "stream": True,
            # Qwen3 は考える過程を出力して遅くなるので切る(C1)
            "think": False,
            # モデルを常駐させ、読み込みの待ちをなくす
            "keep_alive": -1,
            "options": {"num_predict": NUM_PREDICT},
        }
        try:
            with (
                httpx.Client(timeout=TIMEOUT) as client,
                client.stream("POST", self._url, json=payload) as response,
            ):
                if response.status_code != 200:
                    raise LlmUnavailable(f"ollama status {response.status_code}")
                for line in response.iter_lines():
                    if not line.strip():
                        continue
                    data = json.loads(line)
                    if "error" in data:
                        raise LlmUnavailable("ollama error")
                    text = data.get("message", {}).get("content", "")
                    if text:
                        yield text
                    if data.get("done"):
                        return
            # done を受け取らずに終わった。返事が途中で切れている
            raise LlmUnavailable("stream ended before done")
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            raise LlmUnavailable(type(exc).__name__) from exc


class FakeChatModel:
    """決まった返事を少しずつ返す。推論用の PC がなくても画面の流れを確かめるため。

    Attributes:
        reply: 返す返事。
        delay_ms: 1文字ごとに待つ時間(ミリ秒)。
        fail_after: この文字数を返した後に失敗する。0 なら1文字も返さずに失敗する。
            None なら失敗しない。試験で推論の失敗を再現するため。
    """

    def __init__(
        self,
        reply: str = "そうなんですね。もう少し聞かせてくださいね",
        delay_ms: int = 0,
        fail_after: int | None = None,
    ) -> None:
        """作る。

        Args:
            reply: 返す返事。
            delay_ms: 1文字ごとに待つ時間(ミリ秒)。
            fail_after: この文字数を返した後に失敗する。None なら失敗しない。
        """
        self.reply = reply
        self.delay_ms = delay_ms
        self.fail_after = fail_after

    def stream(self, messages: list[ChatTurn]) -> Iterator[str]:
        """決まった返事を1文字ずつ返す。

        Args:
            messages: 使わない。

        Yields:
            返事の1文字。

        Raises:
            LlmUnavailable: `fail_after` の文字数を返した後。
        """
        for index, char in enumerate(self.reply):
            if self.fail_after is not None and index >= self.fail_after:
                raise LlmUnavailable("fake failure")
            if self.delay_ms:
                time.sleep(self.delay_ms / 1000)
            yield char
        if self.fail_after is not None:
            # 返事を全部返した後に失敗する指定。done の前に切れた場合を再現する
            raise LlmUnavailable("fake failure")


def get_chat_model() -> ChatModel:
    """設定の `llm_backend` に応じた推論を返す。

    試験ではこの関数を差し替えて、返事や失敗のしかたを指定する。

    Returns:
        返事を作る推論。
    """
    settings = get_settings()
    if settings.llm_backend == "fake":
        return FakeChatModel(delay_ms=settings.llm_fake_delay_ms)
    return OllamaChatModel(settings.ollama_base_url, settings.ollama_model)
