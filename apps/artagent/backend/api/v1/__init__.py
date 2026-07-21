"""
API Version 1
=============

V1 REST API endpoints for the Real-Time Audio Agent.

This package provides enterprise-grade REST API endpoints including:
- Health checks and readiness probes
- Call management and lifecycle operations
- Event system monitoring and processing
- Media streaming and transcription services

All endpoints follow OpenAPI 3.0 standards with comprehensive documentation.
"""

from __future__ import annotations

from typing import Any


def __getattr__(name: str) -> Any:
	"""Load the assembled router only when application startup requests it."""
	if name != "v1_router":
		raise AttributeError(name)
	from .router import v1_router

	globals()[name] = v1_router
	return v1_router

__all__ = ["v1_router"]
