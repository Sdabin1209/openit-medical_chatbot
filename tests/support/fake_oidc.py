"""A fake OpenID provider for the login tests: authorize, token and jwks.

A real uvicorn server on a free local port, so Authlib's own client exchanges the code
and fetches the keys over HTTP. The access and refresh tokens come from the fake
identity provider, so the session a login creates can be introspected, refreshed and
ended like any other. Codes are single-use, the PKCE verifier and the client secret are
checked, and the ID token is signed with an RSA key generated here. The published key
names no algorithm, so only the client's own list says which signatures it takes.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import socket
import time
from types import TracebackType
from typing import Any, Literal, Self
from urllib.parse import parse_qsl, urlencode

import uvicorn
from joserfc import jwt
from joserfc.jwk import RSAKey
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from tests.support.fake_identity import FakeIdentityProvider

_KID = "fake-key"


def _key() -> RSAKey:
    return RSAKey.generate_key(2048, {"kid": _KID, "use": "sig"})


class FakeOidcProvider:
    def __init__(
        self,
        idp: FakeIdentityProvider,
        *,
        issuer: str,
        client_id: str,
        client_secret: str,
        realm: str = "openit",
    ) -> None:
        self.issuer = issuer
        self.client_id = client_id
        self.client_secret = client_secret
        # The user who "logs in" at the authorize endpoint.
        self.subject = "alice-sub"
        # Claims to change in the ID token; a value of None drops the claim.
        self.claim_overrides: dict[str, Any] = {}
        self.sign_with_unknown_key = False
        # Sign the ID token in a way the client must refuse: unsigned, HMAC keyed with
        # the public key, or the real key under another algorithm.
        self.forged_alg: Literal["none", "HS256", "RS512"] | None = None
        self.omit_id_token = False
        self.authorize_requests: list[dict[str, str]] = []
        self.token_requests: list[dict[str, str]] = []
        self.issued: list[dict[str, Any]] = []
        self._idp = idp
        self._realm = realm
        self._signing_key = _key()
        self._other_key = _key()
        # code -> the authorize request it answers
        self._codes: dict[str, dict[str, str]] = {}
        self._server: uvicorn.Server | None = None
        self._task: asyncio.Task[None] | None = None
        self._port = 0

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    async def __aenter__(self) -> Self:
        prefix = f"/realms/{self._realm}/protocol/openid-connect"
        app = Starlette(
            routes=[
                Route(f"{prefix}/auth", self._authorize),
                Route(f"{prefix}/token", self._token, methods=["POST"]),
                Route(f"{prefix}/certs", self._certs),
            ]
        )
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self._port = sock.getsockname()[1]
        self._server = uvicorn.Server(uvicorn.Config(app, log_level="critical", lifespan="off"))
        self._task = asyncio.create_task(self._server.serve(sockets=[sock]))
        while not self._server.started:
            if self._task.done():
                self._task.result()
                raise RuntimeError("the fake OpenID provider stopped before it started")
            await asyncio.sleep(0.005)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        assert self._server is not None
        assert self._task is not None
        self._server.should_exit = True
        await self._task

    async def _authorize(self, request: Request) -> Response:
        params = dict(request.query_params)
        self.authorize_requests.append(params)
        if params.get("client_id") != self.client_id:
            return Response("unknown client", status_code=400)
        code = secrets.token_urlsafe(16)
        self._codes[code] = params
        query = urlencode({"code": code, "state": params["state"]})
        return RedirectResponse(f"{params['redirect_uri']}?{query}", status_code=302)

    async def _token(self, request: Request) -> Response:
        form = dict(parse_qsl((await request.body()).decode()))
        self.token_requests.append(form)
        expected = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        if request.headers.get("Authorization") != f"Basic {expected}":
            return JSONResponse({"error": "invalid_client"}, status_code=401)
        asked = self._codes.pop(form.get("code", ""), None)
        if (
            asked is None
            or form.get("grant_type") != "authorization_code"
            or form.get("redirect_uri") != asked["redirect_uri"]
            or asked.get("code_challenge_method") != "S256"
            or _challenge(form.get("code_verifier", "")) != asked.get("code_challenge")
        ):
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        tokens = self._idp.login(self.subject)
        body: dict[str, Any] = {
            "access_token": tokens.access_token,
            "refresh_token": tokens.refresh_token,
            "token_type": "Bearer",
            "expires_in": 300,
        }
        if not self.omit_id_token:
            body["id_token"] = self._id_token(asked["nonce"])
        self.issued.append(body)
        return JSONResponse(body)

    async def _certs(self, request: Request) -> Response:
        return JSONResponse({"keys": [self._signing_key.as_dict(private=False)]})

    def _id_token(self, nonce: str) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": self.issuer,
            "aud": self.client_id,
            "azp": self.client_id,
            "sub": self.subject,
            "nonce": nonce,
            "auth_time": now,
            "iat": now,
            "exp": now + 300,
        }
        claims.update(self.claim_overrides)
        claims = {name: value for name, value in claims.items() if value is not None}
        key = self._other_key if self.sign_with_unknown_key else self._signing_key
        alg = self.forged_alg or "RS256"
        header = {"alg": alg, "kid": _KID}
        if alg in ("RS256", "RS512"):
            return jwt.encode(header, claims, key, algorithms=[alg])
        # joserfc refuses to make these two, so they are put together by hand.
        signed = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(claims).encode())}"
        signature = b""
        if alg == "HS256":
            public = key.as_pem(private=False)
            signature = hmac.new(public, signed.encode(), hashlib.sha256).digest()
        return f"{signed}.{_b64(signature)}"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _challenge(verifier: str) -> str:
    return _b64(hashlib.sha256(verifier.encode()).digest())
