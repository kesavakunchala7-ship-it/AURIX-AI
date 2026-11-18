"""Ollama adapter backed by AURIX's existing local HTTP client."""

from app.config import OLLAMA_MODEL
from app.services import ollama_client
from app.services.omniroute.provider import (
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.services.omniroute.types import (
    GenerationRequest,
    GenerationResponse,
    ProviderHealth,
)


class OllamaProvider:
    name = "ollama"

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        messages = self._format_messages(request)
        try:
            if request.model == OLLAMA_MODEL:
                answer = ollama_client.generate_answer(messages)
            else:
                answer = ollama_client.generate_answer(messages, model=request.model)
        except ollama_client.OllamaUnavailableError as exc:
            raise ProviderUnavailableError from exc
        except ollama_client.OllamaTimeoutError as exc:
            raise ProviderTimeoutError from exc
        except ollama_client.OllamaResponseError as exc:
            raise ProviderResponseError from exc

        return GenerationResponse(
            content=answer,
            provider_name=self.name,
            model_name=request.model,
        )

    def check_health(self) -> ProviderHealth:
        available = ollama_client.check_ollama()
        return ProviderHealth(
            provider_name=self.name,
            available=available,
            model_name=OLLAMA_MODEL,
            model_available=ollama_client.check_model() if available else False,
        )

    @staticmethod
    def _format_messages(
        request: GenerationRequest,
    ) -> str | list[dict[str, str]]:
        if (
            request.system_prompt is None
            and request.context is None
            and len(request.messages) == 1
            and request.messages[0].role == "user"
        ):
            return request.messages[0].content

        if (
            request.system_prompt is None
            and len(request.messages) == 1
            and request.messages[0].role == "user"
        ):
            return (
                f"Additional context:\n{request.context}\n\n"
                f"User message:\n{request.messages[0].content}"
            )

        messages: list[dict[str, str]] = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})

        conversation_messages = [
            {"role": message.role, "content": message.content}
            for message in request.messages
        ]
        if request.context:
            user_message_index = next(
                (
                    index
                    for index in range(len(conversation_messages) - 1, -1, -1)
                    if conversation_messages[index]["role"] == "user"
                ),
                None,
            )
            context_prefix = f"Additional context:\n{request.context}\n\n"
            if user_message_index is None:
                conversation_messages.insert(
                    0, {"role": "user", "content": context_prefix.rstrip()}
                )
            else:
                user_message = conversation_messages[user_message_index]
                user_message["content"] = (
                    f"{context_prefix}User message:\n{user_message['content']}"
                )

        messages.extend(conversation_messages)
        return messages
