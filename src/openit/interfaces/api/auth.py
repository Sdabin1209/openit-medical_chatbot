"""The patient-identity seam. Phase 5 replaces `current_patient` with token checking."""

from openit.domain.types import PatientId


class Unauthenticated(Exception):
    """No valid patient identity came with the request."""


async def current_patient() -> PatientId:
    """Default: nobody is authenticated, so an unmodified deployment never opens up."""
    raise Unauthenticated
