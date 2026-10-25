"""The sandbox's errors (docs/CONTRACTS.md, 1.1). Functions raise these instead of
returning error dicts. `message` is one line that is safe to show the model; `fix`
says what would be right (valid values, the closest valid value). `code` is a short
stable name for each kind, for B's registry and for counting errors. None are
transient: the sandbox has no flaky failures of its own, so retrying the same call
gives the same error.
"""

from __future__ import annotations


class SandboxError(Exception):
    code = "error"

    def __init__(self, message: str, fix: str = ""):
        super().__init__(message)
        self.message = message
        self.fix = fix

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "fix": self.fix}

    def __str__(self) -> str:
        return f"{self.message} ({self.fix})" if self.fix else self.message


class NotFound(SandboxError):
    """A record that does not exist."""
    code = "not_found"


class Unavailable(SandboxError):
    """No seat or room, or a cancelled flight."""
    code = "unavailable"


class InvalidArgument(SandboxError):
    """A bad date, an unknown city or airport, a negative count, a missing night count,
    a message with neither a trip nor a thread, a message that is not a draft."""
    code = "invalid"


class PolicyViolation(SandboxError):
    """Only from confirm_booking: the booking breaks the travel policy."""
    code = "policy"
