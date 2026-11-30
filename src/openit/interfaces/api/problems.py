"""RFC 9457 problem details. The UI is Korean only, so titles and details are Korean."""

import logging
from collections.abc import Mapping
from typing import Final

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from openit.application.errors import (
    ApiKeyLimitReached,
    ApiKeyNotFound,
    CsrfMismatch,
    IdentityUnavailable,
    InvalidUtterance,
    NoActiveQuestionnaire,
    NotApproved,
    NotAuthenticated,
    QuestionnaireVersionConflict,
    RateLimited,
    ReauthenticationRequired,
    SessionBusy,
    SessionNotActive,
    SessionNotFound,
    TurnOutOfDate,
)
from openit.domain.revisit import ItemNotRevisitable
from openit.interfaces.api.auth import WebNotAuthenticated, delete_session_cookie
from openit.interfaces.api.login import LoginCallbackFailed

log = structlog.get_logger("openit.api")
_log = logging.getLogger(__name__)


LOGIN_ERROR_PATH: Final = "/login-error"
_PROBLEM_TYPE_PREFIX: Final = "/problems/"


def problem(
    status: int,
    title: str,
    detail: str,
    kind: str = "about:blank",
    extensions: Mapping[str, object] | None = None,
) -> JSONResponse:
    """`kind` is a short name the screen can branch on; it becomes the type `/problems/<kind>`.
    `extensions` are the type's own members (RFC 9457 §3.2)."""
    type_uri = kind if kind == "about:blank" else f"{_PROBLEM_TYPE_PREFIX}{kind}"
    return JSONResponse(
        content={
            **(extensions or {}),
            "type": type_uri,
            "title": title,
            "status": status,
            "detail": detail,
        },
        status_code=status,
        media_type="application/problem+json",
    )


def _auth_failure(kind: str) -> None:
    """One line per failure, naming its kind only: never a sub, token or cookie (design §9)."""
    _log.warning("authentication failed", extra={"error_kind": f"auth:{kind}"})


def _refused(kind: str) -> None:
    """One line per request the application refused, naming its kind only: no id, label
    or input (design §15.21, ASVS 16.3.2, 16.3.3). An unknown route or method is not
    such a refusal and is not logged."""
    _log.warning("request refused", extra={"error_kind": f"refused:{kind}"})


async def _not_authenticated(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, NotAuthenticated)
    _auth_failure(exc.reason)
    response = problem(401, "로그인이 필요함", "로그인이 필요합니다.", "not-authenticated")
    response.headers["WWW-Authenticate"] = "Bearer"
    # Only the cookie that came with a web request and failed goes. An API 401, or one
    # without the cookie, touches none: a cross-site link must not log anyone out (R13).
    if isinstance(exc, WebNotAuthenticated):
        delete_session_cookie(response)
    return response


async def _not_approved(_request: Request, _exc: Exception) -> JSONResponse:
    # Pending approval and revoked look the same: the account's state is not told.
    _auth_failure("not_approved")
    return problem(403, "승인되지 않음", "이 기능을 쓸 권한이 없습니다.", "not-approved")


async def _csrf_mismatch(_request: Request, _exc: Exception) -> JSONResponse:
    _auth_failure("csrf")
    return problem(
        403,
        "승인되지 않음",
        "요청을 확인할 수 없습니다. 화면을 새로 고친 뒤 다시 시도하세요.",
        "csrf",
    )


async def _login_failed(_request: Request, exc: Exception) -> RedirectResponse:
    # Nothing of the callback's parameters is repeated, here or in the log. The class
    # of the failure behind it tells a wrong secret from an unreachable Keycloak; its
    # message is never logged (ruling R18). The browser lands on the page that says so.
    cause = exc.__cause__
    _auth_failure("callback" if cause is None else f"callback:{type(cause).__name__}")
    return RedirectResponse(LOGIN_ERROR_PATH, status_code=303)


async def _reauthentication_required(_request: Request, _exc: Exception) -> JSONResponse:
    _auth_failure("reauthentication")
    return problem(
        403,
        "다시 로그인 필요",
        "이 작업은 최근에 로그인한 경우에만 할 수 있습니다. 다시 로그인하세요.",
        "reauthentication-required",
    )


async def _identity_unavailable(_request: Request, _exc: Exception) -> JSONResponse:
    _auth_failure("idp_unavailable")
    return problem(
        503,
        "인증 서버 응답 없음",
        "인증 서버가 응답하지 않습니다. 잠시 후 다시 시도하세요.",
        "identity-unavailable",
    )


async def _rate_limited(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RateLimited)
    _auth_failure("rate_limited")
    response = problem(429, "요청이 너무 많음", "잠시 후 다시 시도하세요.", "rate-limited")
    response.headers["Retry-After"] = str(exc.retry_after)
    return response


async def _key_limit(_request: Request, _exc: Exception) -> JSONResponse:
    _refused("key_limit")
    return problem(
        409,
        "API 키 한도 초과",
        "API 키를 더 만들 수 없습니다. 쓰지 않는 키를 지우세요.",
        "api-key-limit",
    )


async def _key_not_found(_request: Request, _exc: Exception) -> JSONResponse:
    _refused("not_found")
    return problem(
        404, "API 키를 찾을 수 없음", "해당 API 키를 찾을 수 없습니다.", "api-key-not-found"
    )


async def _not_found(_request: Request, _exc: Exception) -> JSONResponse:
    # Another patient's questionnaire and a missing one look the same, here as well.
    _refused("not_found")
    return problem(404, "문진을 찾을 수 없음", "해당 문진을 찾을 수 없습니다.", "session-not-found")


async def _busy(_request: Request, _exc: Exception) -> JSONResponse:
    return problem(
        409,
        "처리 중",
        "이 문진의 이전 응답을 처리하는 중입니다. 잠시 후 다시 시도하세요.",
        "session-busy",
    )


async def _not_active(_request: Request, _exc: Exception) -> JSONResponse:
    return problem(409, "종료된 문진", "이미 종료된 문진입니다.", "session-not-active")


async def _out_of_date(_request: Request, _exc: Exception) -> JSONResponse:
    return problem(
        409,
        "지난 대화에 대한 말",
        "대화가 이미 더 진행되었습니다. 대화를 다시 읽고 확인한 뒤 보내세요.",
        "turn-out-of-date",
    )


async def _not_revisitable(_request: Request, exc: Exception) -> JSONResponse:
    # Named by its id, as the request sent it: the page the patient chose it on was not
    # the session's (an item now current, turned off or not reached yet).
    assert isinstance(exc, ItemNotRevisitable)
    return problem(
        409,
        "다시 답할 수 없는 문항",
        "이 문항은 지금 다시 답할 수 없습니다. 문진표를 다시 읽고 확인하세요.",
        "item-not-revisitable",
        {"item_id": exc.item_id},
    )


async def _invalid_utterance(_request: Request, _exc: Exception) -> JSONResponse:
    _refused("invalid_input")
    return problem(422, "보낼 수 없는 말", "입력한 내용을 처리할 수 없습니다.", "invalid-utterance")


async def _validation(_request: Request, _exc: Exception) -> JSONResponse:
    _refused("invalid_input")
    return problem(422, "잘못된 요청", "요청 형식이 올바르지 않습니다.", "invalid-request")


async def _no_questionnaire(_request: Request, _exc: Exception) -> JSONResponse:
    return problem(
        503, "문진표 준비 안 됨", "사용할 수 있는 문진표가 아직 없습니다.", "no-questionnaire"
    )


async def _version_conflict(_request: Request, _exc: Exception) -> JSONResponse:
    return problem(
        500,
        "문진표 판 충돌",
        "같은 판 번호에 다른 내용의 문진표가 등록되어 있습니다. 운영자는 판 번호를 올리세요.",
    )


async def _http_error(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    response = problem(
        exc.status_code, "요청을 처리할 수 없음", "요청한 주소나 방법이 올바르지 않습니다."
    )
    for name, value in (exc.headers or {}).items():
        response.headers[name] = value
    return response


async def _internal(_request: Request, exc: Exception) -> JSONResponse:
    # Only the class name is logged; the message and traceback can carry patient words.
    log.log(logging.ERROR, "unhandled_exception", error_kind=f"internal:{type(exc).__name__}")
    return problem(500, "서버 오류", "처리 중 오류가 발생했습니다. 잠시 후 다시 시도하세요.")


def register_problem_handlers(app: FastAPI) -> None:
    app.add_exception_handler(NotAuthenticated, _not_authenticated)
    app.add_exception_handler(NotApproved, _not_approved)
    app.add_exception_handler(CsrfMismatch, _csrf_mismatch)
    app.add_exception_handler(IdentityUnavailable, _identity_unavailable)
    app.add_exception_handler(RateLimited, _rate_limited)
    app.add_exception_handler(ReauthenticationRequired, _reauthentication_required)
    app.add_exception_handler(LoginCallbackFailed, _login_failed)
    app.add_exception_handler(ApiKeyLimitReached, _key_limit)
    app.add_exception_handler(ApiKeyNotFound, _key_not_found)
    app.add_exception_handler(SessionNotFound, _not_found)
    app.add_exception_handler(SessionBusy, _busy)
    app.add_exception_handler(SessionNotActive, _not_active)
    app.add_exception_handler(TurnOutOfDate, _out_of_date)
    app.add_exception_handler(ItemNotRevisitable, _not_revisitable)
    app.add_exception_handler(InvalidUtterance, _invalid_utterance)
    app.add_exception_handler(RequestValidationError, _validation)
    app.add_exception_handler(NoActiveQuestionnaire, _no_questionnaire)
    app.add_exception_handler(QuestionnaireVersionConflict, _version_conflict)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _internal)
