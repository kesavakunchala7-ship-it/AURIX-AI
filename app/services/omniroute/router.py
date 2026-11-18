"""Select and dispatch requests to the configured default provider."""

from threading import BoundedSemaphore

from app.config import (
    OMNIROUTE_DEFAULT_PROVIDER,
    OMNIROUTE_MAX_CONCURRENT_GENERATIONS,
)
from app.services.omniroute.ollama_provider import OllamaProvider
from app.services.omniroute.provider import AIProvider, ProviderCapacityError
from app.services.omniroute.types import (
    GenerationRequest,
    GenerationResponse,
    ProviderHealth,
)


class OmniRoute:
    """Dispatch requests to one explicitly configured provider, without fallback."""

    def __init__(
        self,
        providers: dict[str, AIProvider],
        default_provider: str,
        max_concurrent_generations: int = OMNIROUTE_MAX_CONCURRENT_GENERATIONS,
    ) -> None:
        if default_provider not in providers:
            raise ValueError(f"Unknown OmniRoute provider: {default_provider}")
        if max_concurrent_generations < 1:
            raise ValueError("Maximum concurrent generations must be positive.")
        self._providers = providers
        self._default_provider = default_provider
        self._generation_slots = BoundedSemaphore(max_concurrent_generations)

    @property
    def default_provider(self) -> str:
        return self._default_provider

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        if not self._generation_slots.acquire(blocking=False):
            raise ProviderCapacityError("Generation capacity is currently full.")
        try:
            return self._providers[self._default_provider].generate(request)
        finally:
            self._generation_slots.release()

    def check_health(self) -> ProviderHealth:
        return self._providers[self._default_provider].check_health()


router = OmniRoute(
    providers={"ollama": OllamaProvider()},
    default_provider=OMNIROUTE_DEFAULT_PROVIDER,
)
