from __future__ import annotations

import logging
import re

from homeassistant import config_entries, core
from homeassistant.helpers import device_registry as dr
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError, ConfigEntryNotReady

from .const import (
    DOMAIN,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_DEVICE_UUID,
    CONF_RAW_HARDNESS_DH,
    CONF_SOFTENED_HARDNESS_DH,
    CONF_RAW_SODIUM_MG_L,
    DEFAULT_RAW_HARDNESS_DH,
    DEFAULT_SOFTENED_HARDNESS_DH,
    DEFAULT_RAW_SODIUM_MG_L,
    LIVE_OPTION_KEYS,
)
from .coordinator import IquaSoftenerCoordinator
from .number import _cloud_hardness_dh_from_kv, _get_opt_float

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[str] = ["sensor", "binary_sensor", "number"]


def _slugify_pwa(value: str) -> str:
    """Return a stable, HA-friendly slug for PWA strings."""
    s = str(value or "").strip().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def _get_merged_entry_data(entry: config_entries.ConfigEntry) -> dict:
    """Merge entry.data + entry.options (options override data)."""
    merged = dict(entry.data)
    if entry.options:
        merged.update(entry.options)
    return merged


async def async_setup_entry(hass: core.HomeAssistant, entry: config_entries.ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})

    merged = _get_merged_entry_data(entry)

    # Backward compatible aliases (older versions may have used username/device_id etc.)
    # Feel free to extend if you had other historic keys.
    email = merged.get(CONF_EMAIL) or merged.get("username") or merged.get("user") or merged.get("mail")
    password = merged.get(CONF_PASSWORD) or merged.get("pass") or merged.get("pwd")
    device_uuid = merged.get(CONF_DEVICE_UUID) or merged.get("device_id") or merged.get("device_serial_number")

    # If options contain the keys but data doesn't -> migrate into entry.data for stability
    # (Optional, but helps avoid future issues)
    migrate_payload = {}
    if CONF_EMAIL not in entry.data and merged.get(CONF_EMAIL):
        migrate_payload[CONF_EMAIL] = merged[CONF_EMAIL]
    if CONF_PASSWORD not in entry.data and merged.get(CONF_PASSWORD):
        migrate_payload[CONF_PASSWORD] = merged[CONF_PASSWORD]
    if CONF_DEVICE_UUID not in entry.data and merged.get(CONF_DEVICE_UUID):
        migrate_payload[CONF_DEVICE_UUID] = merged[CONF_DEVICE_UUID]

    if migrate_payload:
        new_data = dict(entry.data)
        new_data.update(migrate_payload)
        hass.config_entries.async_update_entry(entry, data=new_data)
        # refresh merged after migration
        merged = _get_merged_entry_data(entry)
        email = merged.get(CONF_EMAIL) or email
        password = merged.get(CONF_PASSWORD) or password
        device_uuid = merged.get(CONF_DEVICE_UUID) or device_uuid

    # Hard validation: these are required
    missing = []
    if not email:
        missing.append(CONF_EMAIL)
    if not password:
        missing.append(CONF_PASSWORD)
    if not device_uuid:
        missing.append(CONF_DEVICE_UUID)

    if missing:
        # Not a temporary condition -> ConfigEntryError (no endless retries)
        raise ConfigEntryError(
            f"Missing required configuration keys in config entry: {', '.join(missing)}. "
            "Please remove the iQua Softener integration and add it again."
        )

    coordinator = IquaSoftenerCoordinator(
        hass,
        email=str(email),
        password=str(password),
        device_uuid=str(device_uuid),
    )
    coordinator.iqua_entry = entry
    # Store coordinator for platforms
    hass.data[DOMAIN][entry.entry_id] = {
        "coordinator": coordinator,
        CONF_DEVICE_UUID: str(device_uuid),
    }


    try:
        await coordinator.async_load_baseline()
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryAuthFailed:
        # Wrong credentials -> HA starts the re-authentication flow
        raise
    except Exception as err:
        # Temporary API/network issues -> retry
        _LOGGER.warning("iQua Softener not ready yet: %s", err)
        raise ConfigEntryNotReady from err


    # Seed defaults for the user-tunable values *before* the platforms read them,
    # so the Number entities and sensors start with consistent values.
    _seed_default_options(hass, entry, coordinator)
    hass.data[DOMAIN][entry.entry_id]["options_snapshot"] = dict(entry.options or {})

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # React to option changes (options flow and Number entities).
    entry.async_on_unload(entry.add_update_listener(options_update_listener))

# After platforms are set up, the Device Registry entry exists.
    # Keep the config entry title as "iQua <uuid>" (stable), but rename the *device* in HA
    # to "iQua <model> <pwa>" for a nicer UI prefix in entity names.
    try:
        kv = (coordinator.data or {}).get("kv") or {}
        pwa_raw = kv.get("manufacturing_information.pwa")
        model_raw = kv.get("manufacturing_information.model") or kv.get("manufacturing_information.model_code")
        pwa = _slugify_pwa(pwa_raw) if pwa_raw else None
        model = str(model_raw).strip() if model_raw else None

        if pwa:
            desired_device_name = f"iQua {model} {pwa}".strip() if model else f"iQua {pwa}"
            dev_reg = dr.async_get(hass)
            for dev in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
                # Don't override a user-provided device name
                if dev.name_by_user:
                    continue

                current = dev.name or ""
                # Auto-fix cases:
                # - name contains UUID (fresh install)
                # - name equals "iQua <pwa>" (from a previous buggy auto-rename)
                if (str(device_uuid) in current) or (current.strip().lower() == f"iqua {pwa}".lower()):
                    dev_reg.async_update_device(dev.id, name=desired_device_name)
    except Exception as err:
        _LOGGER.debug("Device rename skipped/failed: %s", err)

    return True


def _seed_default_options(
    hass: core.HomeAssistant, entry: config_entries.ConfigEntry, coordinator: IquaSoftenerCoordinator
) -> None:
    """Make sure hardness/sodium options exist (Number entities persist there)."""
    opts = dict(entry.options or {})
    changed = False

    if _get_opt_float(opts.get(CONF_RAW_HARDNESS_DH)) is None:
        cloud_dh = None
        try:
            kv = (coordinator.data or {}).get("kv") or {}
            if isinstance(kv, dict):
                cloud_dh = _cloud_hardness_dh_from_kv(kv)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Failed to derive cloud hardness default: %s", err)
        opts[CONF_RAW_HARDNESS_DH] = cloud_dh if cloud_dh is not None else DEFAULT_RAW_HARDNESS_DH
        changed = True

    if _get_opt_float(opts.get(CONF_SOFTENED_HARDNESS_DH)) is None:
        opts[CONF_SOFTENED_HARDNESS_DH] = DEFAULT_SOFTENED_HARDNESS_DH
        changed = True

    if _get_opt_float(opts.get(CONF_RAW_SODIUM_MG_L)) is None:
        opts[CONF_RAW_SODIUM_MG_L] = DEFAULT_RAW_SODIUM_MG_L
        changed = True

    if changed:
        hass.config_entries.async_update_entry(entry, options=opts)


async def options_update_listener(hass: core.HomeAssistant, entry: config_entries.ConfigEntry) -> None:
    """Handle option changes.

    Values that entities read live (hardness, sodium, regen self-consumption)
    only need an entity refresh. Everything else (credentials, house meter)
    requires a reload.
    """
    entry_data = hass.data.get(DOMAIN, {}).get(entry.entry_id) or {}
    old = entry_data.get("options_snapshot") or {}
    new = dict(entry.options or {})
    entry_data["options_snapshot"] = new

    changed = {k for k in set(old) | set(new) if old.get(k) != new.get(k)}
    if changed and changed.issubset(set(LIVE_OPTION_KEYS)):
        coordinator = entry_data.get("coordinator")
        if coordinator is not None:
            coordinator.async_update_listeners()
            return

    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: core.HomeAssistant, entry: config_entries.ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)

    return unload_ok
