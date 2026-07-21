"""VoiceLive channel modules."""

from .metrics import (
    record_llm_ttft,
    record_stt_latency,
    record_tts_ttfb,
    record_turn_complete,
)
from .orchestrator import (
    CALL_CENTER_TRIGGER_PHRASES,
    TRANSFER_TOOL_NAMES,
    LiveOrchestrator,
    get_voicelive_orchestrator,
    register_voicelive_orchestrator,
    unregister_voicelive_orchestrator,
)
from .settings import VoiceLiveSettings, get_settings, reload_settings


def __getattr__(name: str):
    """Load the media handler only when callers request its package export."""
    if name == "VoiceLiveSDKHandler":
        from .handler import VoiceLiveSDKHandler

        return VoiceLiveSDKHandler
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "VoiceLiveSDKHandler",
    "record_llm_ttft",
    "record_tts_ttfb",
    "record_stt_latency",
    "record_turn_complete",
    "LiveOrchestrator",
    "TRANSFER_TOOL_NAMES",
    "CALL_CENTER_TRIGGER_PHRASES",
    "VoiceLiveSettings",
    "get_settings",
    "reload_settings",
    "get_voicelive_orchestrator",
    "register_voicelive_orchestrator",
    "unregister_voicelive_orchestrator",
]
