"""The identity port on Keycloak 26.8 over httpx (phase 5 design §3.1, §6, §7, §15.4,
§15.7, §15.10, §15.14; docs/research/keycloak-and-auth.md §2, §3).

- Introspection authenticates as the backend client. Keycloak answers with the roles the
  subject has now, so a revoked role shows at once on a live token.
- Admin REST uses the backend's service-account token, kept in the process until 30 s
  before it expires. The backend client has `kc-admin-api` as a default scope (Task 6
  realm), so the token is accepted by Admin REST without asking for it.
- Refresh and logout authenticate as the web client, whose tokens they are.

An unreachable provider, a timeout, a 5xx, or an answer the adapter cannot use raises
IdentityProviderError. Its message is fixed English and names the endpoint only: no
token, secret or sub, and not the httpx error's text.
"""

import asyncio
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from typing import Any, Final
from urllib.parse import quote
from uuid import uuid4

import httpx

from openit.domain.ports import IdentityProviderError
from openit.domain.token_expiry import access_expiry
from openit.domain.types import CreatedClient, Introspection, Tokens, UserStatus

KEY_PREFIX: Final = "key-"
# The client scope that puts the backend in a token's audience; the realm defines it
# (deploy/keycloak/openit-realm.json). Without it the backend's introspection of a key
# token answers inactive (KC note §2.5).
AUDIENCE_SCOPE: Final = "openit-backend-audience"
# Keycloak's own scope, which it adds to a client with service accounts. Its mappers put
# the caller's address in the token; nothing here reads them.
_SERVICE_ACCOUNT_SCOPE: Final = "service_account"
# The admin token is not reused when it has this little left.
_ADMIN_TOKEN_MARGIN_S: Final = 30.0


class _Unusable(Exception):
    """An answer the adapter cannot read."""


def _quoted(path_value: str) -> str:
    return quote(path_value, safe="")


def _json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError as error:
        raise _Unusable() from error


@contextmanager
def _reading(endpoint: str) -> Iterator[None]:
    """Turn an answer the adapter cannot use (an unexpected status, or a body of the
    wrong shape) into IdentityProviderError. Not chained: the parse error's text may
    quote the body."""
    try:
        yield
    except (_Unusable, KeyError, TypeError, AttributeError, ValueError):
        raise IdentityProviderError(
            f"the identity provider gave an unusable answer: {endpoint}"
        ) from None


def _expect(response: httpx.Response, *statuses: int) -> None:
    if response.status_code not in statuses:
        raise _Unusable()


def _roles(names: Any) -> frozenset[str]:
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise _Unusable()
    return frozenset(names)


class KeycloakIdentityProvider:
    def __init__(
        self,
        internal_url: str,
        realm: str,
        web_client_id: str,
        web_client_secret: str,
        backend_client_id: str,
        backend_client_secret: str,
        *,
        timeout: float = 5.0,
        http: httpx.AsyncClient | None = None,
        page_size: int = 100,
    ) -> None:
        base = internal_url.rstrip("/")
        realm_path = _quoted(realm)
        oidc = f"{base}/realms/{realm_path}/protocol/openid-connect"
        self._token_url = f"{oidc}/token"
        self._introspect_url = f"{oidc}/token/introspect"
        self._logout_url = f"{oidc}/logout"
        self._discovery_url = f"{base}/realms/{realm_path}/.well-known/openid-configuration"
        self._admin_url = f"{base}/admin/realms/{realm_path}"
        self._web = (web_client_id, web_client_secret)
        self._backend = (backend_client_id, backend_client_secret)
        self._timeout = httpx.Timeout(timeout)
        self._owns_http = http is None
        self._http = http if http is not None else httpx.AsyncClient(timeout=self._timeout)
        self._page_size = page_size
        self._admin_token: str | None = None
        self._admin_token_until = 0.0
        self._admin_token_lock = asyncio.Lock()

    async def close(self) -> None:
        """Close the HTTP client if this provider made it."""
        if self._owns_http:
            await self._http.aclose()

    # --- IdentityProvider ---

    async def introspect(self, token: str) -> Introspection:
        endpoint = "introspect"
        response = await self._send(
            "POST", self._introspect_url, endpoint, data={"token": token}, auth=self._backend
        )
        with _reading(endpoint):
            _expect(response, 200)
            body = _json(response)
            if body.get("active") is not True:
                return Introspection(active=False)
            realm_access = body.get("realm_access") or {}
            return Introspection(
                active=True,
                sub=body.get("sub"),
                client_id=body.get("client_id"),
                roles=_roles(realm_access.get("roles", [])),
            )

    async def user_status(self, sub: str) -> UserStatus | None:
        """None only for a 404 on the user itself. A 404 on the role mappings of a user
        that was just found is no answer about the user, and raises: None makes the
        API-key cleanup delete the owner's keys for good."""
        endpoint = "admin users"
        user_path = f"/users/{_quoted(sub)}"
        user = await self._admin("GET", user_path, endpoint)
        if user.status_code == 404:
            return None
        roles = await self._admin("GET", f"{user_path}/role-mappings/realm/composite", endpoint)
        with _reading(endpoint):
            _expect(user, 200)
            _expect(roles, 200)
            enabled = _json(user).get("enabled")
            if not isinstance(enabled, bool):
                raise _Unusable()
            listed = _json(roles)
            if not isinstance(listed, list):
                raise _Unusable()
            return UserStatus(enabled=enabled, roles=_roles([role["name"] for role in listed]))

    async def create_key_client(self, owner_sub: str, label: str) -> CreatedClient:
        """A new key client named by its clientId. `owner_sub` and `label` are not sent
        to Keycloak: ownership and label live only in our api_keys table (ruling R8)."""
        endpoint = "admin clients"
        client_id = f"{KEY_PREFIX}{uuid4()}"
        # No protocolMappers: without manage-realm Keycloak refuses them with 403 (KC
        # note §3.1). The audience comes from the client scope attached below.
        # A key token is only introspected (ASVS 10.4.11): empty scope lists keep the
        # realm's default and optional scopes off, and no role goes into it.
        body = {
            "clientId": client_id,
            "name": client_id,
            "enabled": True,
            "protocol": "openid-connect",
            "publicClient": False,
            "clientAuthenticatorType": "client-secret",
            "serviceAccountsEnabled": True,
            "standardFlowEnabled": False,
            "implicitFlowEnabled": False,
            "directAccessGrantsEnabled": False,
            "fullScopeAllowed": False,
            "defaultClientScopes": [],
            "optionalClientScopes": [],
        }
        made = await self._admin("POST", "/clients", endpoint, json=body)
        with _reading(endpoint):
            _expect(made, 201)
            client_uuid = made.headers.get("location", "").rstrip("/").rsplit("/", 1)[-1]
            if not client_uuid or client_uuid == "clients":
                raise _Unusable()
        try:
            await self._set_scopes(client_uuid)
            secret = await self._admin(
                "GET", f"/clients/{_quoted(client_uuid)}/client-secret", endpoint
            )
            with _reading(endpoint):
                _expect(secret, 200)
                value = _json(secret).get("value")
                if not isinstance(value, str) or not value:
                    raise _Unusable()
        except IdentityProviderError:
            # Best effort: a client left behind is removed by the API-key cleanup.
            with suppress(IdentityProviderError):
                await self.delete_client(client_uuid)
            raise
        return CreatedClient(client_id=client_id, client_uuid=client_uuid, secret=value)

    async def delete_client(self, client_uuid: str) -> None:
        endpoint = "admin clients"
        response = await self._admin("DELETE", f"/clients/{_quoted(client_uuid)}", endpoint)
        with _reading(endpoint):
            _expect(response, 204, 404)

    async def list_key_clients(self) -> list[tuple[str, str]]:
        endpoint = "admin clients"
        found: list[tuple[str, str]] = []
        first = 0
        while True:
            params = {
                "clientId": KEY_PREFIX,
                "search": "true",
                "first": str(first),
                "max": str(self._page_size),
            }
            response = await self._admin("GET", "/clients", endpoint, params=params)
            with _reading(endpoint):
                _expect(response, 200)
                page = _json(response)
                if not isinstance(page, list):
                    raise _Unusable()
                for client in page:
                    client_id, client_uuid = client["clientId"], client["id"]
                    if not isinstance(client_id, str) or not isinstance(client_uuid, str):
                        raise _Unusable()
                    if client_id.startswith(KEY_PREFIX):
                        found.append((client_id, client_uuid))
            if len(page) < self._page_size:
                return found
            first += self._page_size

    async def refresh(self, refresh_token: str) -> Tokens | None:
        endpoint = "token"
        now = datetime.now(UTC)
        response = await self._send(
            "POST",
            self._token_url,
            endpoint,
            data={"grant_type": "refresh_token", "refresh_token": refresh_token},
            auth=self._web,
        )
        with _reading(endpoint):
            if response.status_code == 400 and _json(response).get("error") == "invalid_grant":
                return None
            _expect(response, 200)
            body = _json(response)
            expires_in = body["expires_in"]
            if not isinstance(expires_in, int):
                raise _Unusable()
            return Tokens(
                access_token=body["access_token"],
                refresh_token=body.get("refresh_token", refresh_token),
                id_token=body.get("id_token"),
                access_expires_at=access_expiry(now, expires_in),
            )

    async def end_session(self, refresh_token: str) -> None:
        endpoint = "logout"
        response = await self._send(
            "POST",
            self._logout_url,
            endpoint,
            data={"refresh_token": refresh_token},
            auth=self._web,
        )
        # 400 invalid_grant: the session has already ended, so it is done (ruling R9).
        with _reading(endpoint):
            if response.status_code == 400 and _json(response).get("error") == "invalid_grant":
                return
            _expect(response, 204)

    async def ping(self) -> bool:
        try:
            response = await self._http.get(self._discovery_url, timeout=self._timeout)
        except Exception:
            return False
        return response.status_code == 200

    # --- Internals ---

    async def _set_scopes(self, client_uuid: str) -> None:
        """Leave the new client with the audience scope alone."""
        endpoint = "admin client scopes"
        scopes = await self._admin("GET", "/client-scopes", endpoint)
        with _reading(endpoint):
            _expect(scopes, 200)
            listed = _json(scopes)
            if not isinstance(listed, list):
                raise _Unusable()
            ids = {scope.get("name"): scope["id"] for scope in listed}
            audience = ids[AUDIENCE_SCOPE]
            unwanted = ids.get(_SERVICE_ACCOUNT_SCOPE)
            if not isinstance(audience, str):
                raise _Unusable()
        path = f"/clients/{_quoted(client_uuid)}/default-client-scopes"
        attached = await self._admin("PUT", f"{path}/{_quoted(audience)}", endpoint)
        with _reading(endpoint):
            _expect(attached, 204)
        if unwanted is None:
            return
        removed = await self._admin("DELETE", f"{path}/{_quoted(unwanted)}", endpoint)
        with _reading(endpoint):
            _expect(removed, 204)

    async def _admin(self, method: str, path: str, endpoint: str, **kwargs: Any) -> httpx.Response:
        """An Admin REST call. A 401 means the cached token is no longer accepted: fetch
        a new one and try once more."""
        token = await self._admin_bearer()
        response = await self._admin_once(method, path, endpoint, token, **kwargs)
        if response.status_code == 401:
            token = await self._admin_bearer(stale=token)
            response = await self._admin_once(method, path, endpoint, token, **kwargs)
            if response.status_code == 401:
                raise IdentityProviderError(f"the identity provider refused the {endpoint} call")
        return response

    async def _admin_once(
        self, method: str, path: str, endpoint: str, token: str, **kwargs: Any
    ) -> httpx.Response:
        headers = {"Authorization": f"Bearer {token}"}
        return await self._send(
            method, f"{self._admin_url}{path}", endpoint, headers=headers, **kwargs
        )

    async def _admin_bearer(self, *, stale: str | None = None) -> str:
        """The backend's Admin REST token, from the cache while it has more than 30 s
        left. `stale` is a token Admin REST refused; it is not handed out again."""
        async with self._admin_token_lock:
            token = self._admin_token
            if token is not None and token != stale and time.monotonic() < self._admin_token_until:
                return token
            endpoint = "admin token"
            fetched_at = time.monotonic()
            response = await self._send(
                "POST",
                self._token_url,
                endpoint,
                data={"grant_type": "client_credentials"},
                auth=self._backend,
            )
            with _reading(endpoint):
                _expect(response, 200)
                body = _json(response)
                token, expires_in = body["access_token"], body["expires_in"]
                if not isinstance(token, str) or not isinstance(expires_in, int | float):
                    raise _Unusable()
            self._admin_token = token
            self._admin_token_until = fetched_at + expires_in - _ADMIN_TOKEN_MARGIN_S
            return token

    async def _send(
        self,
        method: str,
        url: str,
        endpoint: str,
        *,
        data: Mapping[str, str] | None = None,
        json: Any = None,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        auth: tuple[str, str] | None = None,
    ) -> httpx.Response:
        """One request. Unreachable, timed out or 5xx raises; any other answer returns."""
        try:
            response = await self._http.request(
                method,
                url,
                data=data,
                json=json,
                params=params,
                headers=headers,
                auth=auth,
                timeout=self._timeout,
            )
        except httpx.TransportError as error:
            raise IdentityProviderError(
                f"the identity provider is unreachable: {endpoint}"
            ) from error
        if response.status_code >= 500:
            raise IdentityProviderError(f"the identity provider failed: {endpoint}")
        return response

    @staticmethod
    def _expect(response: httpx.Response, *statuses: int) -> None:
        if response.status_code not in statuses:
            raise _Unusable()
