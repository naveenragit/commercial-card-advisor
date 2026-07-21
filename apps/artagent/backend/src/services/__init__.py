"""Lazy service exports that avoid loading unrelated cloud SDKs at import time."""

from __future__ import annotations

from importlib import import_module
from typing import Any


_EXPORTS = {
    "AzureOpenAIClient": (".openai_services", "AzureOpenAIClient"),
    "CosmosDBMongoCoreManager": (".cosmosdb_services", "CosmosDBMongoCoreManager"),
    "AzureRedisManager": (".redis_services", "AzureRedisManager"),
    "load_user_profile_by_email": (".session_loader", "load_user_profile_by_email"),
    "load_user_profile_by_client_id": (
        ".session_loader",
        "load_user_profile_by_client_id",
    ),
    "SpeechSynthesizer": (".speech_services", "SpeechSynthesizer"),
    "StreamingSpeechRecognizerFromBytes": (
        ".speech_services",
        "StreamingSpeechRecognizerFromBytes",
    ),
}


def __getattr__(name: str) -> Any:
    """Load a requested service without importing every cloud dependency."""
    try:
        module_name, attribute_name = _EXPORTS[name]
    except KeyError as exc:
        raise AttributeError(name) from exc
    value = getattr(import_module(module_name, __name__), attribute_name)
    globals()[name] = value
    return value

__all__ = [
    "AzureOpenAIClient",
    "CosmosDBMongoCoreManager",
    "AzureRedisManager",
    "load_user_profile_by_email",
    "load_user_profile_by_client_id",
    "SpeechSynthesizer",
    "StreamingSpeechRecognizerFromBytes",
]
