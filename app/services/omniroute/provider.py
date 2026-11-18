"""Provider contract and normalized provider failures."""

from typing import Protocol

from app.services.omniroute.types import (
    GenerationRequest,
    GenerationResponse,
    ProviderHealth,
)


class ProviderError(Exception):
    """Base class for normalized provider failures."""


class ProviderUnavailableError(ProviderError):
    """Raised when a provider cannot be reached."""


class ProviderTimeoutError(ProviderError):
    """Raised when a provider request times out."""


class ProviderResponseError(ProviderError):
    """Raised when a provider returns an unusable response."""


class ProviderCapacityError(ProviderError):
    """Raised when all configured generation slots are occupied."""


class AIProvider(Protocol):
    """Common generation and health-check interface for providers."""

    name: str

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        """Generate a response for a normalized request."""

    def check_health(self) -> ProviderHealth:
        """Return provider and configured-model availability."""
