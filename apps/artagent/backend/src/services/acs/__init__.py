"""ACS service helpers."""

from __future__ import annotations

from typing import Any


def __getattr__(name: str) -> Any:
	"""Load call-transfer dependencies only when the function is requested."""
	if name != "transfer_call":
		raise AttributeError(name)
	from .call_transfer import transfer_call

	globals()[name] = transfer_call
	return transfer_call

__all__ = ["transfer_call"]
