"""Sanitized provider errors, suitable for application logs."""


class ProviderError(Exception):
    code = "provider_error"
    retryable = False

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class UpstreamAccessDenied(ProviderError):
    code = "upstream_access_denied"


class AuthenticationRequired(ProviderError):
    code = "authentication_required"


class InvalidResponse(ProviderError):
    code = "invalid_response"


class TransportError(ProviderError):
    code = "transport_error"


class WritesDisabled(ProviderError):
    code = "writes_disabled"


class MutationOutcomeUnknown(ProviderError):
    """Reconcile account state before considering another attempt."""

    code = "mutation_outcome_unknown"
