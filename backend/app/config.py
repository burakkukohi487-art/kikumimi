"""環境変数から読み込むアプリの設定。"""

from functools import lru_cache

from pydantic import field_validator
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
    """

    model_config = SettingsConfigDict(extra="ignore")

    database_url: str = "mysql+pymysql://kikumimi:kikumimi@localhost:3306/kikumimi?charset=utf8mb4"
    app_base_url: str = "http://localhost:3000"
    cookie_secure: bool = False
    device_ttl_minutes: int | None = None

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

    @field_validator("app_base_url")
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
