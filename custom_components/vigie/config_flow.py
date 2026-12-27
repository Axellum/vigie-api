"""Config flow: the place to watch and, folded under "Advanced", the address of the instance (the public one is filled in); options: the poll, the river
radius, the radius and minimum magnitude of the earthquakes, and the weather of the place with the dashboard card (on by default)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE, CONF_NAME, CONF_URL
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    LocationSelector,
    LocationSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import VigieClient, VigieConnectionError, VigieResponseError, normalize_url
from .const import (
    CONF_EXPERIMENTAL_PREALERT,
    CONF_LOCATION,
    CONF_QUAKE_MIN_MAGNITUDE,
    CONF_QUAKE_RADIUS_KM,
    CONF_RIVER_RADIUS_KM,
    CONF_SCAN_INTERVAL_MIN,
    CONF_WEATHER_AND_CARD,
    DEFAULT_EXPERIMENTAL_PREALERT,
    DEFAULT_QUAKE_MIN_MAGNITUDE,
    DEFAULT_QUAKE_RADIUS_KM,
    DEFAULT_RIVER_RADIUS_KM,
    DEFAULT_SCAN_INTERVAL_MIN,
    DEFAULT_WEATHER_AND_CARD,
    DOMAIN,
    MAX_QUAKE_MIN_MAGNITUDE,
    MAX_QUAKE_RADIUS_KM,
    MAX_RIVER_RADIUS_KM,
    MAX_SCAN_INTERVAL_MIN,
    MIN_QUAKE_MIN_MAGNITUDE,
    MIN_QUAKE_RADIUS_KM,
    MIN_RIVER_RADIUS_KM,
    MIN_SCAN_INTERVAL_MIN,
    NAME,
    PUBLIC_INSTANCE_URL,
)

# Shown in the help of the address field (through placeholders: a translated string may not hold a URL).
EXAMPLE_URL = "http://vigie.local:8080"
# The part of the form most people never open: the address, which only those who run their own instance change.
SECTION_ADVANCED = "advanced"


def unique_id_for(url: str, latitude: float, longitude: float) -> str:
    """One entry per instance and place: the same address and the same place (to about 11 m) is the same entry."""
    return f"{url}|{latitude:.4f}|{longitude:.4f}"


class VigieConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up one watched place on one Vigie API instance."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> VigieOptionsFlow:
        """The options of an entry: the poll interval and the river radius."""
        return VigieOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """First setup: name, place (the home zone by default), and the address of the instance, folded."""
        return await self._async_form("user", user_input, None)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the address or the place of an entry (its entities keep their identity)."""
        return await self._async_form("reconfigure", user_input, self._get_reconfigure_entry())

    async def _async_form(self, step_id: str, user_input: dict[str, Any] | None, entry: ConfigEntry | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                url = normalize_url(user_input[SECTION_ADVANCED][CONF_URL])
            except ValueError:
                errors["base"] = "invalid_url"  # said above the form: Home Assistant shows no error beside a field of a section
            else:
                if error := await self._async_check(url):
                    errors["base"] = error
                else:
                    location = user_input[CONF_LOCATION]
                    latitude, longitude = float(location[CONF_LATITUDE]), float(location[CONF_LONGITUDE])
                    unique_id = unique_id_for(url, latitude, longitude)
                    data = {CONF_URL: url, CONF_LATITUDE: latitude, CONF_LONGITUDE: longitude}
                    if entry is None:
                        await self.async_set_unique_id(unique_id)
                        self._abort_if_unique_id_configured()
                        return self.async_create_entry(title=user_input[CONF_NAME], data=data)
                    if any(other.entry_id != entry.entry_id and other.unique_id == unique_id for other in self._async_current_entries()):
                        return self.async_abort(reason="already_configured")
                    return self.async_update_reload_and_abort(entry, unique_id=unique_id, title=user_input[CONF_NAME], data=data)

        defaults = self._defaults(user_input, entry)
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(CONF_LOCATION): LocationSelector(LocationSelectorConfig(radius=False)),
                # folded while it holds the public instance and nothing went wrong: an address to correct is in sight
                vol.Required(SECTION_ADVANCED): section(
                    vol.Schema({vol.Required(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL))}),
                    {"collapsed": not errors and defaults[SECTION_ADVANCED][CONF_URL] == PUBLIC_INSTANCE_URL},
                ),
            }
        )
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, defaults),
            errors=errors,
            description_placeholders={"example": EXAMPLE_URL, "public": PUBLIC_INSTANCE_URL},  # hassfest: no URL in a translated string
        )

    def _defaults(self, user_input: dict[str, Any] | None, entry: ConfigEntry | None) -> dict[str, Any]:
        """What the form shows: what was just typed, else the entry, else the public instance and the home zone of Home Assistant."""
        if user_input is not None:
            return user_input
        if entry is not None:
            return {
                CONF_NAME: entry.title,
                SECTION_ADVANCED: {CONF_URL: entry.data[CONF_URL]},
                CONF_LOCATION: {CONF_LATITUDE: entry.data[CONF_LATITUDE], CONF_LONGITUDE: entry.data[CONF_LONGITUDE]},
            }
        home = self.hass.states.get("zone.home")
        latitude = home.attributes.get(CONF_LATITUDE) if home else None
        longitude = home.attributes.get(CONF_LONGITUDE) if home else None
        return {
            CONF_NAME: f"{NAME} {self.hass.config.location_name}",
            SECTION_ADVANCED: {CONF_URL: PUBLIC_INSTANCE_URL},
            CONF_LOCATION: {
                CONF_LATITUDE: latitude if latitude is not None else self.hass.config.latitude,
                CONF_LONGITUDE: longitude if longitude is not None else self.hass.config.longitude,
            },
        }

    async def _async_check(self, url: str) -> str:
        """An empty string when `/v1/health` of the address answers like a Vigie API, else the key of the error."""
        try:
            await VigieClient(async_get_clientsession(self.hass), url).health()
        except VigieConnectionError:
            return "cannot_connect"
        except VigieResponseError:
            return "invalid_response"
        return ""


class VigieOptionsFlow(OptionsFlowWithReload):
    """The poll interval, the river radius, the earthquakes' radius and minimum magnitude, the weather of the place and the
    dashboard card (on by default), and the experimental pre-alert (off by default); the entry is reloaded when they change."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show or save the options."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_SCAN_INTERVAL_MIN: int(round(user_input[CONF_SCAN_INTERVAL_MIN])),
                    CONF_RIVER_RADIUS_KM: int(round(user_input[CONF_RIVER_RADIUS_KM])),
                    CONF_QUAKE_RADIUS_KM: int(round(user_input[CONF_QUAKE_RADIUS_KM])),
                    CONF_QUAKE_MIN_MAGNITUDE: round(float(user_input[CONF_QUAKE_MIN_MAGNITUDE]), 1),
                    CONF_EXPERIMENTAL_PREALERT: user_input.get(CONF_EXPERIMENTAL_PREALERT) is True,
                    CONF_WEATHER_AND_CARD: user_input.get(CONF_WEATHER_AND_CARD, DEFAULT_WEATHER_AND_CARD) is True,
                }
            )
        schema = vol.Schema(
            {
                vol.Required(CONF_SCAN_INTERVAL_MIN): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL_MIN,
                        max=MAX_SCAN_INTERVAL_MIN,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),
                vol.Required(CONF_RIVER_RADIUS_KM): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_RIVER_RADIUS_KM,
                        max=MAX_RIVER_RADIUS_KM,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="km",
                    )
                ),
                vol.Required(CONF_QUAKE_RADIUS_KM): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_QUAKE_RADIUS_KM,
                        max=MAX_QUAKE_RADIUS_KM,
                        step=10,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="km",
                    )
                ),
                vol.Required(CONF_QUAKE_MIN_MAGNITUDE): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_QUAKE_MIN_MAGNITUDE,
                        max=MAX_QUAKE_MIN_MAGNITUDE,
                        step=0.1,
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(CONF_WEATHER_AND_CARD, default=DEFAULT_WEATHER_AND_CARD): BooleanSelector(),
                vol.Optional(CONF_EXPERIMENTAL_PREALERT, default=DEFAULT_EXPERIMENTAL_PREALERT): BooleanSelector(),
            }
        )
        current = {
            CONF_SCAN_INTERVAL_MIN: DEFAULT_SCAN_INTERVAL_MIN,
            CONF_RIVER_RADIUS_KM: DEFAULT_RIVER_RADIUS_KM,
            CONF_QUAKE_RADIUS_KM: DEFAULT_QUAKE_RADIUS_KM,
            CONF_QUAKE_MIN_MAGNITUDE: DEFAULT_QUAKE_MIN_MAGNITUDE,
            CONF_EXPERIMENTAL_PREALERT: DEFAULT_EXPERIMENTAL_PREALERT,
            CONF_WEATHER_AND_CARD: DEFAULT_WEATHER_AND_CARD,
            **self.config_entry.options,
        }
        return self.async_show_form(step_id="init", data_schema=self.add_suggested_values_to_schema(schema, current))
