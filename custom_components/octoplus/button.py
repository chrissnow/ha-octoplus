"""Octoplus buttons: scratch the scratchcard, claim its prize, spin the wheel."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import OctoplusConfigEntry
from .api import OctoplusError
from .coordinator import describe_offer
from .entity import OctoplusEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OctoplusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[ButtonEntity] = [ScratchButton(coordinator, "scratch"), SpinButton(coordinator, "spin")]
    # Manual prize claim only when auto-claim is off (otherwise prizes are claimed on win).
    if not coordinator.auto_claim:
        entities.append(ClaimPrizeButton(coordinator, "claim_prize"))
    async_add_entities(entities)

    # Per-offer claim buttons were replaced by the Octoplus card; remove leftovers,
    # and drop the claim-prize button if auto-claim has since been turned on.
    registry = er.async_get(hass)
    prize_uid = f"{coordinator.account}_claim_prize"
    for reg in er.async_entries_for_config_entry(registry, entry.entry_id):
        if reg.domain != "button":
            continue
        if reg.unique_id == prize_uid:
            if coordinator.auto_claim:
                registry.async_remove(reg.entity_id)
        elif reg.unique_id.startswith(f"{coordinator.account}_claim_"):
            registry.async_remove(reg.entity_id)


class ScratchButton(OctoplusEntity, ButtonEntity):
    _attr_icon = "mdi:gesture-tap"

    @property
    def available(self) -> bool:
        sc = (self.coordinator.data or {}).get("scratch") or {}
        return super().available and bool(sc.get("activeSession")) and not sc.get("scratchcard")

    async def async_press(self) -> None:
        sc = self.coordinator.data["scratch"]
        if not sc["activeSession"] or sc["scratchcard"]:
            raise HomeAssistantError("No unscratched scratchcard right now")
        try:
            await self.coordinator.async_scratch(
                sc["activeSession"]["externalReference"], from_button=True
            )
        except OctoplusError as err:
            raise HomeAssistantError(f"Scratch failed: {err}") from err


class ClaimPrizeButton(OctoplusEntity, ButtonEntity):
    _attr_icon = "mdi:gift-open"

    @property
    def available(self) -> bool:
        card = ((self.coordinator.data or {}).get("scratch") or {}).get("scratchcard") or {}
        return (
            super().available
            and card.get("status") == "PRIZE_NOT_YET_CLAIMED"
            and bool(card.get("offer"))
        )

    @property
    def extra_state_attributes(self) -> dict:
        card = ((self.coordinator.data or {}).get("scratch") or {}).get("scratchcard") or {}
        offer = card.get("offer")
        return {"prize": describe_offer(offer) if offer else None}

    async def async_press(self) -> None:
        try:
            await self.coordinator.async_claim_scratch_prize()
        except OctoplusError as err:
            raise HomeAssistantError(f"Claim failed: {err}") from err


class SpinButton(OctoplusEntity, ButtonEntity):
    _attr_icon = "mdi:ship-wheel"

    @property
    def available(self) -> bool:
        sp = (self.coordinator.data or {}).get("spins") or {}
        return super().available and any(
            ((sp.get(f) or {}).get("spinsAllowed") or 0) > 0 for f in ("electricity", "gas")
        )

    async def async_press(self) -> None:
        try:
            await self.coordinator.async_spin(from_button=True)
        except OctoplusError as err:
            raise HomeAssistantError(f"Spin failed: {err}") from err
