"""RFC 9457 problem details. The UI is Korean only, so titles and details are Korean."""

import logging

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from openit.application.errors import (
    InvalidUtterance,
    NoActiveQuestionnaire,
    QuestionnaireVersionConflict,
    SessionBusy,
    SessionNotActive,
    SessionNotFound,
)
from openit.interfaces.api.auth import Unauthenticated

log = structlog.get_logger("openit.api")


def problem(status: int, title: str, detail: str) -> JSONResponse:
    return JSONResponse(
        content={"type": "about:blank", "title": title, "status": status, "detail": detail},
        status_code=status,
        media_type="application/problem+json",
    )


async def _unauthenticated(_request: Request, _exc: Exception) -> JSONResponse:
    response = problem(401, "인증 필요", "로그인이 필요합니다.")
    response.headers["WWW-Authenticate"] = "Bearer"
    return response


async def _not_found(_request: Request, _exc: Exception) -> JSONResponse:
    return problem(404, "문진을 찾을 수 없음", "해당 문진을 찾을 수 없습니다.")


async def _busy(_request: Request, _exc: Exception) -> JSONResponse:
    return problem(
        409, "처리 중", "이 문진의 이전 응답을 처리하는 중입니다. 잠시 후 다시 시도하세요."
    )


async def _not_active(_request: Request, _exc: Exception) -> JSONResponse:
    return problem(409, "종료된 문진", "이미 종료된 문진입니다.")


async def _invalid_utterance(_request: Request, _exc: Exception) -> JSONResponse:
    return problem(422, "보낼 수 없는 말", "입력한 내용을 처리할 수 없습니다.")


async def _validation(_request: Request, _exc: Exception) -> JSONResponse:
    return problem(422, "잘못된 요청", "요청 형식이 올바르지 않습니다.")


async def _no_questionnaire(_request: Request, _exc: Exception) -> JSONResponse:
    return problem(503, "문진표 준비 안 됨", "사용할 수 있는 문진표가 아직 없습니다.")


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
    app.add_exception_handler(Unauthenticated, _unauthenticated)
    app.add_exception_handler(SessionNotFound, _not_found)
    app.add_exception_handler(SessionBusy, _busy)
    app.add_exception_handler(SessionNotActive, _not_active)
    app.add_exception_handler(InvalidUtterance, _invalid_utterance)
    app.add_exception_handler(RequestValidationError, _validation)
    app.add_exception_handler(NoActiveQuestionnaire, _no_questionnaire)
    app.add_exception_handler(QuestionnaireVersionConflict, _version_conflict)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _internal)
