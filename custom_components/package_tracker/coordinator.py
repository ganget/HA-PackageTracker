"""Coordinator: per-parcel polling policy, budgets, backoff and events."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CARRIER,
    CONF_KEEP_DELIVERED_DAYS,
    CONF_POSTAL_CODE,
    CONF_QUIET_HOURS,
    CONF_TRACKING_NUMBER,
    DEFAULT_KEEP_DELIVERED_DAYS,
    DEFAULT_QUIET_HOURS,
    DOMAIN,
    EVENT_DELIVERED,
    EVENT_ETA_CHANGED,
    EVENT_OUT_FOR_DELIVERY,
    EVENT_STATUS_CHANGED,
    MAX_BACKOFF,
    QUIET_END_HOUR,
    QUIET_START_HOUR,
    RATE_LIMIT_COOLDOWN,
    SUBENTRY_PARCEL,
    TICK_INTERVAL,
)
from .providers.base import (
    AuthError,
    NotFound,
    Provider,
    ProviderError,
    RateLimited,
    Status,
)

_LOGGER = logging.getLogger(__name__)

# How often a parcel in a given status is polled (minutes).
POLL_MINUTES: dict[str, int] = {
    Status.OUT_FOR_DELIVERY: 15,
    Status.IN_TRANSIT: 45,
    Status.READY_FOR_PICKUP: 60,
    Status.EXCEPTION: 60,
    Status.PRE_TRANSIT: 90,
    Status.UNKNOWN: 90,
}
BACKOFF_BASE = timedelta(minutes=15)


def new_state() -> dict[str, Any]:
    return {
        CONF_CARRIER: None,
        CONF_TRACKING_NUMBER: None,
        CONF_POSTAL_CODE: None,
        "name": None,
        "status": Status.UNKNOWN.value,
        "description": None,
        "location": None,
        "updated": None,
        "eta": None,
        "eta_end": None,
        "eta_has_time": True,  # False: only the day is known
        "delivered_at": None,
        "initialized": False,  # True after the first successful poll
        "next_poll": None,
        "fail_count": 0,
    }


class PackageCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Holds runtime state for every parcel subentry, keyed by subentry id."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        providers: dict[str, Provider],
        store: Store,
    ) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=TICK_INTERVAL
        )
        self.providers = providers
        self._store = store
        self.state: dict[str, dict[str, Any]] = {}
        self._calls: dict[str, int] = {}
        self._calls_day = dt_util.utcnow().date()
        self._budget_warned: set[str] = set()
        self._cooldown: dict[str, datetime] = {}
        self._force = False

    # ----- persistence / sync with subentries -----
    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        self.state = stored.get("parcels", {})
        self._sync_subentries()

    def _sync_subentries(self) -> None:
        subs = {
            sid: sub
            for sid, sub in self.config_entry.subentries.items()
            if sub.subentry_type == SUBENTRY_PARCEL
        }
        for sid, sub in subs.items():
            st = self.state.setdefault(sid, new_state())
            st[CONF_CARRIER] = sub.data[CONF_CARRIER]
            st[CONF_TRACKING_NUMBER] = sub.data[CONF_TRACKING_NUMBER]
            st[CONF_POSTAL_CODE] = sub.data.get(CONF_POSTAL_CODE)
            st["name"] = sub.title
        for sid in [s for s in self.state if s not in subs]:
            del self.state[sid]

    # ----- helpers for entities -----
    def active_parcels(self) -> list[dict[str, Any]]:
        return [
            p for p in (self.data or {}).values() if p["status"] != Status.DELIVERED
        ]

    async def async_force_refresh(self) -> None:
        """Poll every undelivered parcel now, ignoring schedules and quiet hours."""
        self._force = True
        await self.async_refresh()

    # ----- polling -----
    @property
    def _keep_days(self) -> int:
        return int(
            self.config_entry.options.get(CONF_KEEP_DELIVERED_DAYS, DEFAULT_KEEP_DELIVERED_DAYS)
        )

    def _in_quiet_hours(self, now: datetime) -> bool:
        if not self.config_entry.options.get(CONF_QUIET_HOURS, DEFAULT_QUIET_HOURS):
            return False
        return QUIET_START_HOUR <= dt_util.as_local(now).hour < QUIET_END_HOUR

    def _budget_ok(self, provider: Provider, now: datetime) -> bool:
        if now.date() != self._calls_day:
            self._calls_day = now.date()
            self._calls.clear()
            self._budget_warned.clear()
        if provider.daily_budget is None:
            return True
        if self._calls.get(provider.name, 0) < provider.daily_budget:
            return True
        if provider.name not in self._budget_warned:
            self._budget_warned.add(provider.name)
            _LOGGER.warning(
                "%s: daily call budget (%s) used up; pausing until tomorrow (UTC)",
                provider.name,
                provider.daily_budget,
            )
        return False

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        now = dt_util.utcnow()
        force, self._force = self._force, False
        self._sync_subentries()
        quiet = not force and self._in_quiet_hours(now)
        to_remove: list[str] = []

        try:
            for sid, st in self.state.items():
                if st["status"] == Status.DELIVERED:
                    done = dt_util.parse_datetime(st["delivered_at"] or "")
                    if done and now - done > timedelta(days=self._keep_days):
                        to_remove.append(sid)
                    continue

                due = dt_util.parse_datetime(st["next_poll"]) if st["next_poll"] else None
                if due is not None:  # never-polled parcels are always due
                    if quiet or (not force and due > now):
                        continue

                provider = self.providers.get(st[CONF_CARRIER])
                if provider is None:
                    continue
                if not force and self._cooldown.get(provider.name, now) > now:
                    continue
                if not self._budget_ok(provider, now):
                    continue

                self._calls[provider.name] = self._calls.get(provider.name, 0) + 1
                await self._poll(st, provider, now)
        finally:
            await self._store.async_save({"parcels": self.state})

        for sid in to_remove:
            self.hass.config_entries.async_remove_subentry(self.config_entry, sid)
        return self.state

    async def _poll(self, st: dict[str, Any], provider: Provider, now: datetime) -> None:
        label = f"{st[CONF_CARRIER]}:{st[CONF_TRACKING_NUMBER]}"
        try:
            res = await provider.track(st[CONF_TRACKING_NUMBER], st[CONF_POSTAL_CODE])
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except RateLimited as err:
            self._cooldown[provider.name] = now + RATE_LIMIT_COOLDOWN
            _LOGGER.warning("%s; pausing %s for an hour", err, provider.name)
            return
        except NotFound:
            _LOGGER.debug("%s not known by the carrier yet", label)
            self._schedule_next(st, now, Status.UNKNOWN)
            return
        except ProviderError as err:
            st["fail_count"] += 1
            delay = min(BACKOFF_BASE * 2 ** st["fail_count"], MAX_BACKOFF)
            st["next_poll"] = (now + delay).isoformat()
            # Log loudly once, then quietly, so a carrier outage doesn't spam the log.
            level = logging.WARNING if st["fail_count"] == 1 else logging.DEBUG
            _LOGGER.log(level, "%s: %s (retrying in %s)", label, err, delay)
            return

        if st["fail_count"]:
            _LOGGER.info("%s: carrier is reachable again", label)
            st["fail_count"] = 0

        old_status = st["status"]
        old_eta = st["eta"]
        st.update(
            status=res.status.value,
            description=res.description,
            location=res.location,
            updated=res.updated.isoformat() if res.updated else None,
            eta=res.eta.isoformat() if res.eta else None,
            eta_end=res.eta_end.isoformat() if res.eta_end else None,
            eta_has_time=res.eta_has_time,
        )
        if res.status == Status.DELIVERED and not st["delivered_at"]:
            st["delivered_at"] = now.isoformat()
        self._schedule_next(st, now, res.status)

        if st["initialized"]:
            self._fire_events(st, old_status, old_eta)
        st["initialized"] = True

    @staticmethod
    def _schedule_next(st: dict[str, Any], now: datetime, status: Status) -> None:
        if status == Status.DELIVERED:
            st["next_poll"] = None
            return
        minutes = POLL_MINUTES.get(status, 90)
        st["next_poll"] = (now + timedelta(minutes=minutes)).isoformat()

    def _fire_events(self, st: dict[str, Any], old_status: str, old_eta: str | None) -> None:
        payload = {
            "carrier": st[CONF_CARRIER],
            "tracking_number": st[CONF_TRACKING_NUMBER],
            "name": st["name"],
            "description": st["description"],
            "location": st["location"],
            "eta": st["eta"],
            "eta_has_time": st.get("eta_has_time", True),
            "eta_end": st.get("eta_end"),
        }
        new_status = st["status"]
        if new_status != old_status:
            self.hass.bus.async_fire(
                EVENT_STATUS_CHANGED,
                {**payload, "old_status": old_status, "new_status": new_status},
            )
            if new_status == Status.DELIVERED:
                self.hass.bus.async_fire(EVENT_DELIVERED, payload)
            elif new_status == Status.OUT_FOR_DELIVERY:
                self.hass.bus.async_fire(EVENT_OUT_FOR_DELIVERY, payload)
        if old_eta and st["eta"] and old_eta != st["eta"] and new_status != Status.DELIVERED:
            self.hass.bus.async_fire(
                EVENT_ETA_CHANGED, {**payload, "old_eta": old_eta, "new_eta": st["eta"]}
            )
