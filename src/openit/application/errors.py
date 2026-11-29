"""Errors the application services raise. The API layer turns them into problem details."""


class SessionNotFound(Exception):
    """The session does not exist, or belongs to another patient."""


class SessionBusy(Exception):
    """Another turn of the session is running."""


class SessionNotActive(Exception):
    """The session has ended, been aborted or been closed."""


class TurnOutOfDate(Exception):
    """The turn was sent from a conversation that has since moved on."""


class InvalidUtterance(Exception):
    """The patient's utterance cannot be sent to the model; `reason` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class QuestionnaireVersionConflict(Exception):
    """The registered version has the same url and version but different content."""

    def __init__(self, url: str, version: str) -> None:
        super().__init__(
            f"questionnaire {url} {version} is registered with different content;"
            " to change the content, raise the version in all three questionnaire files"
        )
        self.url = url
        self.version = version


class NoActiveQuestionnaire(Exception):
    """No questionnaire version has been activated yet."""


# --- Accounts and security (phase 5 design §6, §7, §15.4). Messages are fixed English:
# no sub, token or user name ever goes into one (requirements §9). ---


class NotAuthenticated(Exception):
    """No usable credentials. `reason` is one of `no_credentials`, `inactive`,
    `unknown_session`, `session_expired` or `unknown_key`."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"not authenticated: {reason}")
        self.reason = reason


class NotApproved(Exception):
    """The patient role is missing now: not yet approved, or revoked."""

    def __init__(self) -> None:
        super().__init__("the account is not approved")


class CsrfMismatch(Exception):
    """The request's CSRF token is missing or differs from the session's."""

    def __init__(self) -> None:
        super().__init__("the CSRF token does not match")


class IdentityUnavailable(Exception):
    """The identity provider could not be reached; authentication fails closed."""

    def __init__(self) -> None:
        super().__init__("the identity provider is unavailable")


class RateLimited(Exception):
    """Too many requests; `retry_after` is the seconds to wait."""

    def __init__(self, retry_after: int) -> None:
        super().__init__(f"rate limited; retry after {retry_after} seconds")
        self.retry_after = retry_after


class ApiKeyLimitReached(Exception):
    """The patient already holds the most API keys allowed."""

    def __init__(self) -> None:
        super().__init__("the API key limit is reached")


class ApiKeyNotFound(Exception):
    """The API key does not exist, or belongs to another patient."""

    def __init__(self) -> None:
        super().__init__("the API key does not exist")


class ReauthenticationRequired(Exception):
    """The web session's login is older than the action allows; log in again."""

    def __init__(self) -> None:
        super().__init__("a recent login is required")
