"""TCL Legacy AC (BroadLink 0x4E2E) integration."""
from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_MAC, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import AcState, TclError, TclLegacyAc
from .const import DEFAULT_SCAN_INTERVAL, DEFAULT_TEMPS, DOMAIN

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.CLIMATE, Platform.SWITCH]


class TclCoordinator(DataUpdateCoordinator[AcState]):
    """Polls the AC."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: TclLegacyAc) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.client = client
        # Last set-point seen in cool and in heat. The unit reports a placeholder
        # (often 16) in the other modes, which must not carry over into these.
        self.last_temps: dict[str, int] = {}

    def _remember_temp(self, state: AcState) -> None:
        if state.power and state.mode in DEFAULT_TEMPS:
            self.last_temps[state.mode] = state.target_temp

    async def _async_update_data(self) -> AcState:
        try:
            state = await self.hass.async_add_executor_job(self.client.get_state)
        except TclError as err:
            raise UpdateFailed(str(err)) from err
        self._remember_temp(state)
        return state

    async def async_apply(self, **changes) -> None:
        if self.data is None:
            await self.async_refresh()
        mode = changes.get("mode", self.data.mode)
        entering = mode != self.data.mode or (changes.get("power") and not self.data.power)
        if entering and mode in DEFAULT_TEMPS:
            changes.setdefault("target_temp", self.last_temps.get(mode, DEFAULT_TEMPS[mode]))
        try:
            state = await self.hass.async_add_executor_job(
                lambda: self.client.update(self.data, **changes)
            )
        except TclError as err:
            raise UpdateFailed(str(err)) from err
        self._remember_temp(state)
        self.async_set_updated_data(state)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = TclLegacyAc(entry.data[CONF_HOST], bytes.fromhex(entry.data[CONF_MAC]))
    coordinator = TclCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
