"""Backend-specific exceptions, mapped to HTTP responses by the error-handler middleware.

Service-side bugs raise. Client-side bad-input cases are handled by Pydantic +
Litestar's built-in validators. Domain errors from downstream (Consent Manager,
audit-logger) bubble up as their own typed exceptions and get mapped at the
error-handler.
"""

from __future__ import annotations


class BackendError(Exception):
    """Base for backend-specific errors."""


class UnauthorizedError(BackendError):
    """No / invalid / expired JWT. 401."""


class ForbiddenError(BackendError):
    """Authenticated but not permitted to access this resource. 403."""


class ResourceNotFoundError(BackendError):
    """The requested resource (user, transaction, consent) doesn't exist or
    isn't visible under RLS. 404 (do NOT distinguish missing vs RLS-hidden
    to a client — disclosing the difference is information leakage)."""


class WebhookSignatureInvalidError(BackendError):
    """HMAC mismatch on an incoming webhook. Treat as adversarial: 401."""


class UpstreamServiceError(BackendError):
    """Downstream service (Consent Manager Lambda) returned an error envelope
    or timed out. Maps to 502/504 depending on category.

    ``error_type`` is the Consent Manager's exception class name, carried
    verbatim from the error envelope. ``category`` is coarse and lossy —
    ``invalid_input`` covers both "the Backend sent a malformed request" (our
    bug, a genuine 5xx) and "the webhook signature was invalid" (the caller's
    problem, and not a server error at all). Callers that must tell those apart
    branch on the type, never on the message text.
    """

    def __init__(
        self, message: str, category: str = "internal", error_type: str | None = None
    ) -> None:
        super().__init__(message)
        self.category = category
        self.error_type = error_type


class ServiceUnavailableError(BackendError):
    """An optional, non-core capability is unavailable or not configured.

    Maps to 503, deliberately not 500: nothing is wrong with Velm. The market
    card has no vendor key, or the vendor is down or over quota. The client
    renders the surface as unavailable and everything else keeps working.
    """
