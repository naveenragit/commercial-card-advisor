"""Refreshable exposure policy for the commercial cards vertical."""

from apps.artagent.backend.config import MIDMARKET_CARDS_EXPOSED, get_config_value


def is_midmarket_cards_exposed() -> bool:
    """Return whether new commercial-card navigation and sessions are exposed."""
    value = get_config_value(
        "midmarket-cards/exposed",
        env_var_name="MIDMARKET_CARDS_EXPOSED",
        default=str(MIDMARKET_CARDS_EXPOSED),
    )
    return value.casefold() in {"true", "1", "yes", "on"}


__all__ = ["is_midmarket_cards_exposed"]