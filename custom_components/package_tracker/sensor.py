"""One count sensor per status; attributes list the packages in that status."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import PackageCoordinator
from .providers.base import Status


async def async_setup_entry(
    hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: PackageCoordinator = entry.runtime_data
    async_add_entities(
        StatusCountSensor(coordinator, entry.entry_id, s)
        for s in Status
        if s != Status.UNKNOWN
    )


class StatusCountSensor(CoordinatorEntity[PackageCoordinator], SensorEntity):
    _attr_has_entity_name = True
    _attr_native_unit_of_measurement = "packages"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry_id: str, status: Status) -> None:
        super().__init__(coordinator)
        self._status = status
        self._attr_translation_key = status.value
        self._attr_unique_id = f"{entry_id}_{status.value}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Package Tracker",
            entry_type=DeviceEntryType.SERVICE,
        )

    def _matching(self) -> list[dict]:
        return [
            p for p in self.coordinator.data.values() if p["status"] == self._status.value
        ]

    @property
    def native_value(self) -> int:
        return len(self._matching())

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "packages": [
                {
                    "name": p["name"],
                    "carrier": p["carrier"],
                    "tracking_number": p["tracking_number"],
                    "description": p["description"],
                    "location": p["location"],
                    "eta": p["eta"],
                }
                for p in self._matching()
            ]
        }
