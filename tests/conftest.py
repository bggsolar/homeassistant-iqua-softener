"""Shared fixtures."""
from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest

DEVICE_UUID = "3fad8a58-1996-46ac-a676-418954ee60ac"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom_components in all tests."""
    yield


def make_payload(**kv_overrides: Any) -> dict[str, Any]:
    """Minimal normalized coordinator payload (as returned by _sync_update)."""
    kv: dict[str, Any] = {
        "manufacturing_information.model": "LEYCOsoft PRO",
        "manufacturing_information.pwa": "7383865",
        "configuration.operating_capacity_grains": 30000,
        "program.hardness_grains": 15,
        "water_usage.treated_water": 100000.0,
        "water_usage.water_today": 120.0,
        "water_usage.average_daily_use": 180.0,
        "regenerations.time_since_last_recharge_days": 2,
        "regenerations.time_in_operation_days": 300,
        "regenerations.total_regens": 100,
        "program.regen_time_remaining": 0,
    }
    kv.update(kv_overrides)
    return {"kv": kv, "tables": {}, "raw": {}}


@pytest.fixture
def mock_sync_update():
    """Patch the blocking cloud fetch."""
    with patch(
        "custom_components.iqua_softener.coordinator.IquaSoftenerCoordinator._sync_update",
        side_effect=lambda: make_payload(),
    ) as m:
        yield m
