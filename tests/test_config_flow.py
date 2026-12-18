"""Config flow, options flow and re-authentication."""
from __future__ import annotations

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.iqua_softener.config_flow import CannotConnect, InvalidAuth
from custom_components.iqua_softener.const import (
    CONF_DEVICE_UUID,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_RAW_HARDNESS_DH,
    CONF_RAW_SODIUM_MG_L,
    CONF_REGEN_SELF_CONSUMPTION_L,
    DOMAIN,
)

from .conftest import DEVICE_UUID

VALIDATE = "custom_components.iqua_softener.config_flow._validate_login"


async def test_user_flow_creates_entry(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    with patch(VALIDATE), patch("custom_components.iqua_softener.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_EMAIL: " a@b.de ", CONF_PASSWORD: "pw", CONF_DEVICE_UUID: DEVICE_UUID},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_EMAIL] == "a@b.de"


async def test_user_flow_invalid_auth(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with patch(VALIDATE, side_effect=InvalidAuth):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_EMAIL: "a@b.de", CONF_PASSWORD: "bad", CONF_DEVICE_UUID: DEVICE_UUID},
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_cannot_connect(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with patch(VALIDATE, side_effect=CannotConnect):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_EMAIL: "a@b.de", CONF_PASSWORD: "pw", CONF_DEVICE_UUID: DEVICE_UUID},
        )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_options_flow_keeps_number_values_and_saves_regen(hass, mock_sync_update):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DEVICE_UUID,
        data={CONF_EMAIL: "a@b.de", CONF_PASSWORD: "pw", CONF_DEVICE_UUID: DEVICE_UUID},
        options={CONF_RAW_HARDNESS_DH: 14.5, CONF_RAW_SODIUM_MG_L: 50.0},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_EMAIL: "a@b.de",
            CONF_PASSWORD: "pw",
            CONF_DEVICE_UUID: DEVICE_UUID,
            "house_watermeter_unit_mode": "auto",
            CONF_REGEN_SELF_CONSUMPTION_L: 80.0,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_RAW_HARDNESS_DH] == 14.5
    assert entry.options[CONF_RAW_SODIUM_MG_L] == 50.0
    assert entry.options[CONF_REGEN_SELF_CONSUMPTION_L] == 80.0


async def test_reauth_updates_credentials(hass, mock_sync_update):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DEVICE_UUID,
        data={CONF_EMAIL: "a@b.de", CONF_PASSWORD: "old", CONF_DEVICE_UUID: DEVICE_UUID},
        options={CONF_PASSWORD: "old"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    with patch(VALIDATE):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_EMAIL: "a@b.de", CONF_PASSWORD: "new"}
        )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "new"
    assert entry.options[CONF_PASSWORD] == "new"
