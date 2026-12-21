"""Button to refresh all parcels now."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import PackageCoordinator
from .entity import PackageGlobalEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([RefreshButton(entry.runtime_data)])


class RefreshButton(PackageGlobalEntity, ButtonEntity):
    _attr_translation_key = "refresh"

    def __init__(self, coordinator: PackageCoordinator) -> None:
        super().__init__(coordinator, "refresh")

    async def async_press(self) -> None:
        await self.coordinator.async_force_refresh()
