"""FastAPI アプリの組み立て。"""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import errors
from app.errors import ApiError, error_body
from app.routers import auth, device, device_forms, entries, groups, requests, wishes

# API の一覧は contracts/api.md で管理するので、自動生成の文書は公開しない
app = FastAPI(title="kikumimi", docs_url=None, redoc_url=None, openapi_url=None)

_BODY_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _has_body(request: Request) -> bool:
    """リクエストに本文があるかを、ヘッダーから判定する。

    本文を読まずに判定するのは、middleware で本文を読むと後段で読めなくなるためである。

    Args:
        request: リクエスト。

    Returns:
        本文があれば True。
    """
    if request.headers.get("transfer-encoding"):
        return True
    length = request.headers.get("content-length")
    return length is not None and length.strip() not in ("", "0")


def _is_json(request: Request) -> bool:
    """Content-Type が `application/json` かを判定する。`; charset=...` は無視する。

    Args:
        request: リクエスト。

    Returns:
        JSON なら True。
    """
    content_type = request.headers.get("content-type", "")
    return content_type.split(";", 1)[0].strip().lower() == "application/json"


@app.middleware("http")
async def require_json_body(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """本文のある更新系のリクエストは JSON のみ受け付ける。

    他サイトのフォームは `application/json` を送れないので、SameSite=Lax の Cookie と
    合わせて CSRF を防ぐ(R13)。FastAPI は Content-Type がなくても本文を JSON として
    読むため、ここで明示的に拒否する。
    """
    if request.method in _BODY_METHODS and _has_body(request) and not _is_json(request):
        return JSONResponse(status_code=422, content=error_body(errors.VALIDATION_ERROR))
    return await call_next(request)


@app.exception_handler(ApiError)
async def handle_api_error(_: Request, exc: ApiError) -> JSONResponse:
    """アプリが投げたエラーを、統一した形で返す。"""
    return JSONResponse(status_code=exc.status, content=error_body(exc.code))


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
    """入力の形式の誤りを 422 で返す。

    どの項目が誤りかは返さない。利用者向けの文言は frontend が状況に応じて出し分けるためである。
    """
    return JSONResponse(status_code=422, content=error_body(errors.VALIDATION_ERROR))


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    """未定義のパスやメソッドへのアクセスも、統一した形で返す。"""
    if exc.status_code == 404:
        code = errors.NOT_FOUND
    elif exc.status_code == 405:
        code = errors.METHOD_NOT_ALLOWED
    else:
        code = str(exc.detail).lower().replace(" ", "_")
    return JSONResponse(
        status_code=exc.status_code, content=error_body(code), headers=exc.headers
    )


app.include_router(auth.router)
app.include_router(groups.router)
app.include_router(entries.router)
app.include_router(device.router)
app.include_router(requests.router)
app.include_router(device_forms.router)
app.include_router(wishes.router)
