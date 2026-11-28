"""Errors the application services raise. The API layer turns them into problem details."""


class SessionNotFound(Exception):
    """The session does not exist, or belongs to another patient."""


class SessionBusy(Exception):
    """Another turn of the session is running."""


class SessionNotActive(Exception):
    """The session has ended, been aborted or been closed."""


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
