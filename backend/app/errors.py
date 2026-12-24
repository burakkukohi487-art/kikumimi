"""API のエラーの形をそろえる。

エラーはすべて `{"error": {"code": "..."}}` の形で返す。表示する文言は frontend が持つ。
"""

# コードの一覧は specs/001-admin-auth/contracts/api.md と一致させる
VALIDATION_ERROR = "validation_error"
NOT_FOUND = "not_found"
METHOD_NOT_ALLOWED = "method_not_allowed"
NOT_AUTHENTICATED = "not_authenticated"
OWNER_REQUIRED = "owner_required"
DEVICE_NOT_FOUND = "device_not_found"
EMAIL_TAKEN = "email_taken"
INVALID_CREDENTIALS = "invalid_credentials"
INVALID_CODE = "invalid_code"
CODE_UNAVAILABLE = "code_unavailable"
DEVICE_BUSY = "device_busy"
# 1つのブラウザで管理者と利用者を同時に使わせない(FR-044、R19)
DEVICE_IN_USE = "device_in_use"
ADMIN_LOGGED_IN = "admin_logged_in"
ALREADY_DECIDED = "already_decided"
DEVICE_EXPIRED = "device_expired"
LAST_OWNER = "last_owner"
# AI との会話(specs/002-ai-chat/contracts/api.md)
NO_CONVERSATION = "no_conversation"
REPLY_IN_PROGRESS = "reply_in_progress"


class ApiError(Exception):
    """API のエラー応答を表す例外。

    Attributes:
        status: HTTP のステータスコード。
        code: エラーコード。
    """

    def __init__(self, status: int, code: str) -> None:
        """エラーを作る。

        Args:
            status: HTTP のステータスコード。
            code: エラーコード。
        """
        super().__init__(code)
        self.status = status
        self.code = code


def error_body(code: str) -> dict[str, dict[str, str]]:
    """エラー応答の本文を作る。

    Args:
        code: エラーコード。

    Returns:
        `{"error": {"code": code}}`。
    """
    return {"error": {"code": code}}
