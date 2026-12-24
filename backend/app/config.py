"""環境変数から読み込むアプリの設定。"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """アプリの設定。

    値の意味と推奨値は、リポジトリのルートの env.example に記載している。

    Attributes:
        database_url: アプリが使う DB の接続先。
        app_base_url: 入口のリンクと QR に使う、利用者や管理者の端末から届くアドレス。
        cookie_secure: Cookie に Secure 属性を付けるか。HTTP の開発環境と展示会の LAN では
            false にする。true にすると HTTP では Cookie が保存されない(R12)。
        device_ttl_minutes: 端末の有効期間(分)。None なら期限なし(R5)。
        llm_backend: 返事を作る推論の実装。`ollama` は推論用の PC、`fake` は決まった返事を
            返す。推論用の PC がなくても画面の流れを確かめられるようにするため(002 の C11)。
        ollama_base_url: 推論用の PC の Ollama の URL。
        ollama_model: Ollama のモデル名。
        llm_max_parallel: 同時に返事を作る数(推論の枠、C5)。推論用の PC の
            `OLLAMA_NUM_PARALLEL` と同じ値にする。超えた要求は待つよう案内する。
        llm_fake_delay_ms: `fake` が1文字ごとに待つ時間(ミリ秒)。少しずつの表示を見るため。
        conversation_idle_minutes: 無操作で会話を終えるまでの分数(FR-006)。試験でだけ縮める。
    """

    model_config = SettingsConfigDict(extra="ignore")

    database_url: str = "mysql+pymysql://kikumimi:kikumimi@localhost:3306/kikumimi?charset=utf8mb4"
    app_base_url: str = "http://localhost:3000"
    cookie_secure: bool = False
    device_ttl_minutes: int | None = None
    llm_backend: Literal["ollama", "fake"] = "ollama"
    ollama_base_url: str = "http://192.168.50.10:11434"
    ollama_model: str = "qwen3:8b"
    llm_max_parallel: int = Field(default=3, gt=0)
    llm_fake_delay_ms: int = Field(default=30, ge=0)
    conversation_idle_minutes: int = Field(default=10, gt=0)

    @field_validator("device_ttl_minutes", mode="before")
    @classmethod
    def _empty_means_no_limit(cls, value: object) -> object:
        """空の `DEVICE_TTL_MINUTES` を、期限なし(None)にする。

        Args:
            value: 環境変数の値。

        Returns:
            空なら None、それ以外はそのままの値。
        """
        # compose.yaml は未設定の変数を空文字で渡すので、空を「期限なし」として扱う
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @field_validator("device_ttl_minutes")
    @classmethod
    def _must_be_positive(cls, value: int | None) -> int | None:
        """端末の有効期間が正の整数であることを確かめる。

        Args:
            value: 有効期間(分)。None は期限なし。

        Returns:
            そのままの値。

        Raises:
            ValueError: 0 以下の場合。
        """
        # 0 や負の値は、登録した直後に端末が使えなくなるので、設定の誤りとして起動を止める
        if value is not None and value <= 0:
            raise ValueError("DEVICE_TTL_MINUTES は空か正の整数にしてください")
        return value

    @field_validator("app_base_url", "ollama_base_url")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        """`APP_BASE_URL` の末尾の `/` を取り除く。

        Args:
            value: 環境変数の値。

        Returns:
            末尾に `/` のない URL。
        """
        # URL を組み立てるときに // が重ならないようにする
        return value.rstrip("/")


@lru_cache
def get_settings() -> Settings:
    """設定を返す。

    起動中に何度も環境変数を読み直さないよう、1つのインスタンスを使い回す。
    試験ではこのインスタンスの属性を書き換えて、端末の有効期間などを切り替える。

    Returns:
        アプリの設定。
    """
    return Settings()
