# Changelog

## 2.5.2
- Fix: Derived sensors (house meter, mixing, effective hardness, sodium) recalculate as soon as the house water meter reports after an HA restart, instead of staying "unknown" until the next iQua poll (15 min).

## 2.5.1
- Fix: Sensors are populated directly from the first refresh after (re)start. Before, they stayed "unknown" until the next poll (now 15 minutes).
- Fix: Daily counters and the smoothed hardness restore their state before the first update (daily values no longer restart at 0 after an HA restart).

## 2.5.0
- Change: Default polling interval 15 minutes (shorter intervals get the IP blocked by the iQua cloud).
- Change: Default raw water hardness 12.0 °dH.
- Fix: Hardness, sodium and regeneration self-consumption changes apply immediately (options update listener; entities read values live, no reload needed).
- Fix: Saving the options dialog no longer wipes hardness/sodium values; regeneration self-consumption is now actually stored.
- Fix: "Days since last regeneration", "Avg daily use (calculated)" and "Avg days between regenerations (calculated)" are calculated in normal operation again (were only computed before capacity tracking was ready).
- Fix: Cloud hardness in ppm is no longer divided by 17.1 when deriving the initial raw water hardness.
- Feature: Credentials are validated in the config flow; re-authentication flow when the cloud rejects the login (HTTP 401).
- Improvement: Fewer API requests per poll (removed unused GET /auth, GET /login and /device-or-summary).
- Improvement: Config/options/re-auth translations (de/en), entity selector for the house meter can be cleared.
- Maintenance: CI with hassfest, HACS validation and pytest; tests added; duplicate files removed from the component folder; README rewritten.

## 2.4.28.6
- Fix: Pass and initialize regen_self_consumption_l for raw/softened daily fraction sensors.
- Change: Default raw water hardness set to 8.0 °dH.
- Change: Default raw sodium set to 80.0 mg/L.


## 2.4.28.5
- Improvement: Network/DNS backoff to reduce errors during internet outages (skip /live and /debug while backoff active; continue with partial data).


## 2.4.28.4
- Fix: Import regen_self_consumption_l constants in config_flow (prevent NameError in options flow).


## 2.4.28.3
- Fix: Options flow schema for regen_self_consumption_l (missing key caused 500 error).


## 2.4.28.2
- Fix: Remove regen_self_consumption_l from smoothed hardness sensor (was incorrectly passed to base).
- Fix: Options flow schema cleanup for regen_self_consumption_l.


## 2.4.28.1
- Fix: Options/config flow schema for regeneration self-consumption (prevent 500 error in UI).


## 2.4.28
- Feature: Configurable regeneration self-consumption (liters, default 100) deducted from daily house consumption for mixing/verschnitt and effective hardness.


## 2.4.27.2
- Improvement: Fallback operating_capacity_grains/hardness_grains from last known values when /debug is skipped (HTTP 429 backoff).
- Maintenance: Throttle repetitive "missing operating_capacity/hardness" debug logs (max once/hour per device).


## 2.4.27.1
- Fix: Handle debug=None when /debug is skipped during 429 backoff (prevent NoneType.get crash).


## 2.4.27
- Fix: Skip /debug when /live is rate-limited (HTTP 429) to prevent cascading failures; continue with partial data.


## 2.4.26
- Fix: Daily baseline guard for effective hardness today (prevent 0 °dH artifacts when daily counters are missing at day start).
- Improvement: Hold-last behavior when daily volumes are missing or no usage yet today.



## 2.4.24
- Fix: Regeneration handling for treated capacity/remaining capacity (prevent stale-cloud snapshots from blocking reset).
- Maintenance: Version bump and packaging.

