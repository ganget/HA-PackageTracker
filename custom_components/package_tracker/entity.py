"""Base entities."""
from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_CARRIER, DOMAIN
from .coordinator import PackageCoordinator


class PackageGlobalEntity(CoordinatorEntity[PackageCoordinator]):
    """Entity that belongs to the integration's main device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: PackageCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Package Tracker",
            entry_type=DeviceEntryType.SERVICE,
        )


class PackageParcelEntity(CoordinatorEntity[PackageCoordinator]):
    """Entity that belongs to one parcel (config subentry)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: PackageCoordinator, subentry_id: str, key: str) -> None:
        super().__init__(coordinator)
        self._subentry_id = subentry_id
        sub = coordinator.config_entry.subentries[subentry_id]
        self._attr_unique_id = f"{subentry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, subentry_id)},
            name=sub.title,
            manufacturer=str(sub.data[CONF_CARRIER]).upper(),
            model="Parcel",
        )

    @property
    def parcel(self) -> dict[str, Any] | None:
        return (self.coordinator.data or {}).get(self._subentry_id)

    @property
    def available(self) -> bool:
        return super().available and self.parcel is not None
