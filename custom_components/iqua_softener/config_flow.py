from __future__ import annotations

import logging
from typing import Any

from collections.abc import Mapping

import requests
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from .coordinator import DEFAULT_API_BASE_URL, DEFAULT_APP_ORIGIN, DEFAULT_USER_AGENT
from .const import (
    DOMAIN,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_DEVICE_UUID,
    CONF_HOUSE_WATERMETER_ENTITY,
    CONF_REGEN_SELF_CONSUMPTION_L,
    DEFAULT_REGEN_SELF_CONSUMPTION_L,
    CONF_HOUSE_WATERMETER_UNIT_MODE,
    CONF_HOUSE_WATERMETER_FACTOR,
    HOUSE_UNIT_MODE_AUTO,
    HOUSE_UNIT_MODE_M3,
    HOUSE_UNIT_MODE_L,
    HOUSE_UNIT_MODE_FACTOR,
)

_LOGGER = logging.getLogger(__name__)


STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Required(CONF_DEVICE_UUID): str,  # UUID, not serial
    }
)


def _opt_float(value: Any) -> float | None:
    """Parse optional float from user input.

    Returns None for empty strings / None.
    Raises vol.Invalid for non-numeric values.
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s:
        return None
    try:
        return float(s.replace(",", "."))
    except Exception as err:
        raise vol.Invalid("not_a_number") from err


DESCRIPTION_PLACEHOLDERS = {"devices_url": "https://app.myiquaapp.com/devices/<UUID>"}


class InvalidAuth(Exception):
    """Credentials rejected by the iQua cloud."""


class CannotConnect(Exception):
    """iQua cloud not reachable."""


def _validate_login(email: str, password: str) -> None:
    """Try to log in to the iQua cloud (blocking, run in executor)."""
    try:
        r = requests.post(
            f"{DEFAULT_API_BASE_URL}/auth/login",
            json={"email": email, "password": password},
            headers={
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept": "application/json",
                "Origin": DEFAULT_APP_ORIGIN,
                "Referer": DEFAULT_APP_ORIGIN + "/",
            },
            timeout=20,
        )
    except requests.exceptions.RequestException as err:
        raise CannotConnect from err
    if r.status_code in (400, 401):
        raise InvalidAuth
    if r.status_code != 200:
        raise CannotConnect
    try:
        token = r.json().get("access_token")
    except ValueError as err:
        raise CannotConnect from err
    if not token:
        raise InvalidAuth


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            device_uuid = user_input[CONF_DEVICE_UUID].strip()

            # Make entry unique per device_uuid
            await self.async_set_unique_id(device_uuid.lower())
            self._abort_if_unique_id_configured()

            errors = await self._async_check_login(email, password)
            if errors:
                return self.async_show_form(
                    step_id="user",
                    description_placeholders=DESCRIPTION_PLACEHOLDERS,
                    data_schema=self.add_suggested_values_to_schema(STEP_USER_SCHEMA, user_input),
                    errors=errors,
                )

            title = f"iQua {device_uuid}"

            return self.async_create_entry(
                title=title,
                data={
                    CONF_EMAIL: email,
                    CONF_PASSWORD: password,
                    CONF_DEVICE_UUID: device_uuid,
                },
            )

        return self.async_show_form(
            step_id="user",
            description_placeholders=DESCRIPTION_PLACEHOLDERS,
            data_schema=STEP_USER_SCHEMA,
            errors=errors,
        )

    async def _async_check_login(self, email: str, password: str) -> dict[str, str]:
        try:
            await self.hass.async_add_executor_job(_validate_login, email, password)
        except InvalidAuth:
            return {"base": "invalid_auth"}
        except CannotConnect:
            return {"base": "cannot_connect"}
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Unexpected error during iQua login check")
            return {"base": "unknown"}
        return {}

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> FlowResult:
        """Start re-authentication after the cloud rejected the credentials."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        merged = dict(entry.data)
        merged.update(entry.options or {})

        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            errors = await self._async_check_login(email, password)
            if not errors:
                new_data = {**entry.data, CONF_EMAIL: email, CONF_PASSWORD: password}
                # Options override data in this integration -> update both.
                new_options = dict(entry.options or {})
                if CONF_EMAIL in new_options:
                    new_options[CONF_EMAIL] = email
                if CONF_PASSWORD in new_options:
                    new_options[CONF_PASSWORD] = password
                self.hass.config_entries.async_update_entry(entry, data=new_data, options=new_options)
                # A loaded entry is reloaded by its update listener; otherwise reload here.
                if entry.state is not config_entries.ConfigEntryState.LOADED:
                    await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        schema = vol.Schema(
            {
                vol.Required(CONF_EMAIL, default=merged.get(CONF_EMAIL, "")): str,
                vol.Required(CONF_PASSWORD): str,
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders={"device_uuid": str(merged.get(CONF_DEVICE_UUID, ""))},
        )

    @staticmethod
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> config_entries.OptionsFlow:
        return OptionsFlowHandler(config_entry)


class OptionsFlowHandler(config_entries.OptionsFlow):
    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._entry = config_entry

    def _build_schema(self, defaults: dict[str, Any]) -> vol.Schema:
        """Build the options form schema."""
        return vol.Schema(
            {
                vol.Required(CONF_EMAIL, default=defaults.get(CONF_EMAIL, "")): str,
                vol.Required(CONF_PASSWORD, default=defaults.get(CONF_PASSWORD, "")): str,
                vol.Required(CONF_DEVICE_UUID, default=defaults.get(CONF_DEVICE_UUID, "")): str,

                # Optional enrichment: house watermeter (for delta + hardness calculations)
                # suggested_value instead of default: an empty default is not a valid
                # entity id, and with a default the field could never be cleared.
                vol.Optional(
                    CONF_HOUSE_WATERMETER_ENTITY,
                    description={"suggested_value": defaults.get(CONF_HOUSE_WATERMETER_ENTITY) or None},
                ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),

                vol.Optional(
                    CONF_REGEN_SELF_CONSUMPTION_L,
                    default=float(defaults.get(CONF_REGEN_SELF_CONSUMPTION_L, DEFAULT_REGEN_SELF_CONSUMPTION_L)),
                ): vol.All(vol.Coerce(float), vol.Range(min=0, max=1000)),
                vol.Required(
                    CONF_HOUSE_WATERMETER_UNIT_MODE,
                    default=defaults.get(CONF_HOUSE_WATERMETER_UNIT_MODE, HOUSE_UNIT_MODE_AUTO),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            HOUSE_UNIT_MODE_AUTO,
                            HOUSE_UNIT_MODE_M3,
                            HOUSE_UNIT_MODE_L,
                            HOUSE_UNIT_MODE_FACTOR,
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(
                    CONF_HOUSE_WATERMETER_FACTOR,
                    default=defaults.get(CONF_HOUSE_WATERMETER_FACTOR, ""),
                ): str,

                # Hardness inputs (°dH) are provided as Number entities (configuration category)
                # after setup. This keeps them editable without going through the options UI.
            }
        )

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            # Normalize optional fields
            house_entity = str(user_input.get(CONF_HOUSE_WATERMETER_ENTITY, "") or "").strip()
            unit_mode = str(user_input.get(CONF_HOUSE_WATERMETER_UNIT_MODE, HOUSE_UNIT_MODE_AUTO) or HOUSE_UNIT_MODE_AUTO)
            factor_raw = user_input.get(CONF_HOUSE_WATERMETER_FACTOR)

            # Validate factor when mode=factor (optional otherwise)
            factor: float | None = _opt_float(factor_raw)
            if unit_mode == HOUSE_UNIT_MODE_FACTOR and (factor is None or factor <= 0):
                errors[CONF_HOUSE_WATERMETER_FACTOR] = "invalid_house_factor"

            # Hardness inputs are configured via Number entities after setup.
            if errors:
                # Keep user-entered values in the form
                schema = self._build_schema(
                    {
                        CONF_EMAIL: user_input.get(CONF_EMAIL, ""),
                        CONF_PASSWORD: user_input.get(CONF_PASSWORD, ""),
                        CONF_DEVICE_UUID: user_input.get(CONF_DEVICE_UUID, ""),
                        CONF_HOUSE_WATERMETER_ENTITY: house_entity,
                        CONF_HOUSE_WATERMETER_UNIT_MODE: unit_mode,
                        CONF_HOUSE_WATERMETER_FACTOR: factor_raw or "",
                        CONF_REGEN_SELF_CONSUMPTION_L: user_input.get(
                            CONF_REGEN_SELF_CONSUMPTION_L, DEFAULT_REGEN_SELF_CONSUMPTION_L
                        ),
                    }
                )
                return self.async_show_form(step_id="init", data_schema=schema, errors=errors)

            # Start from the existing options so values set elsewhere
            # (hardness / sodium Number entities) are not lost.
            data: dict[str, Any] = dict(self._entry.options or {})
            data.update({
                CONF_EMAIL: user_input[CONF_EMAIL].strip(),
                CONF_PASSWORD: user_input[CONF_PASSWORD],
                CONF_DEVICE_UUID: user_input[CONF_DEVICE_UUID].strip(),
                CONF_HOUSE_WATERMETER_ENTITY: house_entity,
                CONF_HOUSE_WATERMETER_UNIT_MODE: unit_mode,
                CONF_REGEN_SELF_CONSUMPTION_L: float(
                    user_input.get(CONF_REGEN_SELF_CONSUMPTION_L, DEFAULT_REGEN_SELF_CONSUMPTION_L)
                ),
            })

            # Store factor only if provided (keeps "missing" semantics)
            if factor is not None:
                data[CONF_HOUSE_WATERMETER_FACTOR] = factor
            else:
                data[CONF_HOUSE_WATERMETER_FACTOR] = ""

            return self.async_create_entry(title="", data=data)

        merged = dict(self._entry.data)
        merged.update(self._entry.options or {})

        defaults = {
            CONF_EMAIL: merged.get(CONF_EMAIL, ""),
            CONF_PASSWORD: merged.get(CONF_PASSWORD, ""),
            CONF_DEVICE_UUID: merged.get(CONF_DEVICE_UUID, ""),
            CONF_HOUSE_WATERMETER_ENTITY: merged.get(CONF_HOUSE_WATERMETER_ENTITY) or "",
            CONF_HOUSE_WATERMETER_UNIT_MODE: merged.get(CONF_HOUSE_WATERMETER_UNIT_MODE) or HOUSE_UNIT_MODE_AUTO,
            CONF_HOUSE_WATERMETER_FACTOR: merged.get(CONF_HOUSE_WATERMETER_FACTOR) or "",
            CONF_REGEN_SELF_CONSUMPTION_L: merged.get(CONF_REGEN_SELF_CONSUMPTION_L, DEFAULT_REGEN_SELF_CONSUMPTION_L),
        }

        schema = self._build_schema(defaults)

        return self.async_show_form(
            step_id="init",
            data_schema=schema,
            errors=errors,
        )
