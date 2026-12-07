"""The dot on a key that opens a page: which entities count, and when one is on."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from deckha.bridge import actions

if TYPE_CHECKING:
    from deckha.bridge.config import BridgeConfig

# What counts by itself, when a page lists nothing.
AUTOMATIC = frozenset({"light", "switch", "input_boolean", "fan", "media_player", "climate"})
_SWITCHED = frozenset({"light", "switch", "input_boolean", "fan"})
_PLAYING = frozenset({"playing", "buffering"})
_WORKING = frozenset({"heating", "preheating", "defrosting", "cooling", "drying"})  # hvac_action
_AMOUNTS = frozenset({"number", "input_number", "sensor", "counter"})
_SILENT = frozenset({"unavailable", "unknown"})


def lit(entity_id: str, state: dict | None) -> bool:
    """Whether the entity is on, as far as the dot is concerned."""
    if state is None or state["state"] in _SILENT:
        return False
    domain, value = actions.domain_of(entity_id), state["state"]
    if domain in _SWITCHED:
        return value == "on"
    if domain == "media_player":
        return value in _PLAYING
    if domain == "climate":
        # A thermostat left in heating all winter says nothing: what it is doing does.
        doing = state.get("attributes", {}).get("hvac_action")
        return value != "off" if doing is None else doing in _WORKING
    if domain == "cover":
        return value != "closed"
    if domain in _AMOUNTS:
        try:
            amount = float(value)
        except ValueError:
            return False
        return math.isfinite(amount) and amount > 0
    return actions.is_on(value, domain)


def watched(config: BridgeConfig, page: str) -> set[str]:
    """The entities that count for a page, those behind the sub-pages it opens included."""
    found: set[str] = set()
    seen: set[str] = set()
    waiting = [page]
    while waiting:
        name = waiting.pop()
        if name in seen:
            continue
        seen.add(name)
        chosen = config.dot_on(name)
        if chosen is not None:
            found.update(chosen)
            continue
        for binding in config.keys_on(name).values():
            if binding.page:
                if config.is_sub(binding.page):
                    waiting.append(binding.page)
            else:
                entities = (binding.show, binding.tap["entity"] if binding.tap else None)
                found.update(
                    entity
                    for entity in entities
                    if entity and actions.domain_of(entity) in AUTOMATIC
                )
    return found
