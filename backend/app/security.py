"""パスワード、トークン、招待コードの生成と検証。"""

import hashlib
import secrets
import string

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# argon2-cffi の既定値(Argon2id)を使う。値を自前で選ぶより、ライブラリの推奨に追従するほうが安全(R3)
_hasher = PasswordHasher()

# 未登録のメールアドレスでログインされたときに検証するハッシュ。起動時に1回だけ作る
_dummy_hash = _hasher.hash(secrets.token_urlsafe(16))

CODE_ALPHABET = string.ascii_lowercase + string.digits
CODE_LENGTH = 6


def hash_password(password: str) -> str:
    """パスワードを復元できない形にする(FR-004)。

    Args:
        password: 平文のパスワード。

    Returns:
        Argon2id のハッシュ。
    """
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """パスワードがハッシュと一致するか確かめる。

    Args:
        password_hash: 保存しているハッシュ。
        password: 入力された平文のパスワード。

    Returns:
        一致すれば True。
    """
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def dummy_verify(password: str) -> None:
    """未登録のメールアドレスでも、登録済みと同じだけ時間をかける。

    すぐに失敗を返すと、応答の速さからメールアドレスが登録済みかを推測される(FR-005、R3)。

    Args:
        password: 入力された平文のパスワード。
    """
    verify_password(_dummy_hash, password)


def new_token() -> str:
    """ログインと端末の Cookie に入れるトークンを作る。

    Returns:
        256ビットのランダムな URL 安全な文字列。
    """
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """トークンを DB に保存する形にする。

    トークン自体が十分に長いランダム値なので、パスワードと違い遅いハッシュは要らない。

    Args:
        token: Cookie から受け取ったトークン。

    Returns:
        SHA-256 の16進数の文字列(64文字)。
    """
    return hashlib.sha256(token.encode()).hexdigest()


def new_entry_token() -> str:
    """入口の識別子を作る。

    URL に載るので推測されにくい値にする(FR-039)。

    Returns:
        128ビットのランダムな URL 安全な文字列(22文字)。
    """
    return secrets.token_urlsafe(16)


def new_code() -> str:
    """招待コードを作る(FR-010)。

    `random` ではなく `secrets` を使い、次のコードを予測されないようにする。

    Returns:
        英小文字と数字の6文字。
    """
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
