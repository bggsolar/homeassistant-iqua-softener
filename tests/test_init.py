"""Setup, live option updates, auth failure, derived metrics, hardness conversion."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.iqua_softener.const import (
    CONF_DEVICE_UUID,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_RAW_HARDNESS_DH,
    DEFAULT_RAW_HARDNESS_DH,
    DOMAIN,
)
from custom_components.iqua_softener.coordinator import UPDATE_INTERVAL
from custom_components.iqua_softener.number import _cloud_hardness_dh_from_kv

from .conftest import DEVICE_UUID


def _entry(hass, **options):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DEVICE_UUID,
        data={CONF_EMAIL: "a@b.de", CONF_PASSWORD: "pw", CONF_DEVICE_UUID: DEVICE_UUID},
        options=options,
    )
    entry.add_to_hass(hass)
    return entry


def test_update_interval_is_15_minutes():
    assert UPDATE_INTERVAL == timedelta(minutes=15)


def test_default_raw_hardness():
    assert DEFAULT_RAW_HARDNESS_DH == 12.0


def test_cloud_hardness_conversion():
    # 15 gpg -> 15 * 17.1 ppm -> / 17.848 = 14.4 °dH
    assert _cloud_hardness_dh_from_kv({"program.hardness_grains": 15}) == 14.4
    # 257 ppm CaCO3 -> 14.4 °dH (previously divided by 17.1 -> 0.8 °dH)
    assert _cloud_hardness_dh_from_kv({"program.hardness_grains": 257}) == 14.4


async def test_setup_and_derived_metrics_available(hass, mock_sync_update):
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    # Run a second poll: by now capacity tracking is ready (IST) and the derived
    # metrics must still be calculated (previously only when not ready).
    await coordinator.async_refresh()
    kv = coordinator.data["kv"]
    assert kv["calculated.capacity_ist_ready"] is True
    assert kv["calculated.days_since_last_regen_days"] == 2
    assert kv["calculated.average_daily_use_l"] == 180.0
    assert kv["calculated.average_days_between_regen_days"] == 3.0


async def test_number_change_applies_without_reload(hass, mock_sync_update):
    entry = _entry(hass, raw_hardness_dh=12.0)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    ent_reg = er.async_get(hass)
    number_id = ent_reg.async_get_entity_id("number", DOMAIN, f"{DOMAIN}_{DEVICE_UUID}_raw_hardness_dh")
    assert number_id is not None

    with patch.object(hass.config_entries, "async_reload") as reload:
        await hass.services.async_call(
            "number", "set_value", {"entity_id": number_id, "value": 18.0}, blocking=True
        )
        await hass.async_block_till_done()
        reload.assert_not_called()

    assert entry.options[CONF_RAW_HARDNESS_DH] == 18.0
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    assert coordinator.get_option(CONF_RAW_HARDNESS_DH) == 18.0


async def test_auth_failure_starts_reauth(hass):
    entry = _entry(hass)
    with patch(
        "custom_components.iqua_softener.coordinator.IquaSoftenerCoordinator._sync_update",
        side_effect=ConfigEntryAuthFailed("401"),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)


async def test_raw_hardness_default_seeded(hass, mock_sync_update):
    # No hardness option set and cloud provides none -> default 12 °dH
    with patch(
        "custom_components.iqua_softener.coordinator.IquaSoftenerCoordinator._sync_update",
        side_effect=lambda: {"kv": {"water_usage.treated_water": 1.0}, "tables": {}, "raw": {}},
    ):
        entry = _entry(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.options[CONF_RAW_HARDNESS_DH] == 12.0


async def test_sensors_have_values_right_after_setup(hass, mock_sync_update):
    """Sensors must be populated from the first refresh, not only after the next poll."""
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    ent_reg = er.async_get(hass)
    entity_id = ent_reg.async_get_entity_id("sensor", DOMAIN, f"{DEVICE_UUID}_treated_water_total_l")
    assert entity_id is not None
    assert hass.states.get(entity_id).state == "100000.0"


async def test_house_meter_available_later_recovers(hass, mock_sync_update):
    """House meter reporting after the first poll must not leave sensors unknown for 15 min."""
    entry = _entry(hass, house_watermeter_entity="sensor.watermeter_value", house_watermeter_unit_mode="auto")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    ent_reg = er.async_get(hass)
    house_id = ent_reg.async_get_entity_id("sensor", DOMAIN, f"{DEVICE_UUID}_house_water_total_l")
    assert hass.states.get(house_id).state == "unknown"

    # Meter reports for the first time (no iQua poll in between)
    hass.states.async_set("sensor.watermeter_value", "657.628", {"unit_of_measurement": "m³"})
    await hass.async_block_till_done()
    assert hass.states.get(house_id).state == "657628.0"
