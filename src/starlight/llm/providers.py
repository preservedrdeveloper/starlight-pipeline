"""Explicit server-side provider registry; the UI cannot supply a remote endpoint."""

from collections.abc import Callable
from dataclasses import dataclass

from . import LLMProvider
from .deepseek import MODEL, DeepSeekProvider


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    name: str
    model: str
    key_env: str
    key_url: str
    factory: Callable[[str], LLMProvider]

    @property
    def key_file(self):
        return f"{self.id}.key"

    def public(self):
        return {
            "provider": self.id,
            "provider_name": self.name,
            "model": self.model,
            "key_file": f"./config/{self.key_file}",
            "key_env": self.key_env,
            "key_url": self.key_url,
        }


PROVIDERS = {
    "deepseek": ProviderSpec(
        "deepseek",
        "DeepSeek",
        MODEL,
        "DEEPSEEK_API_KEY",
        "https://platform.deepseek.com/api_keys",
        DeepSeekProvider,
    )
}


def resolve_provider(name):
    try:
        return PROVIDERS[name]
    except KeyError:
        raise ValueError("Unsupported LLM provider") from None
