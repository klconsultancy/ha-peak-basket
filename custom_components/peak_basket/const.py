"""Constants for Peak Basket."""

from __future__ import annotations

import logging

DOMAIN = "peak_basket"
LOGGER = logging.getLogger(__package__)

SUBENTRY_LOAD = "load"

# Config entry data: the grid connection's sources
CONF_PROFILE = "profile"
CONF_GRID_POWER = "grid_power"
CONF_PV_POWER = "pv_power"
CONF_WINDOW_AVERAGE = "window_average"
CONF_GRID_IMPORT_ENERGY = "grid_import_energy"
CONF_GRID_EXPORT_ENERGY = "grid_export_energy"
CONF_MONTH_PEAK = "month_peak"
CONF_METER_VOLTAGES = "meter_voltages"

# Config entry options: the grid connection's tunables
CONF_PEAK_GOAL = "peak_goal_w"
CONF_MARGIN = "margin_w"
CONF_MAX_AGE = "max_age_s"

DEFAULT_ENTRY_OPTIONS: dict[str, float] = {
    CONF_PEAK_GOAL: 5500.0,
    CONF_MARGIN: 100.0,
    CONF_MAX_AGE: 60.0,
}

# Load subentry data
CONF_LOAD_POWER = "load_power"
CONF_STEER = "steer"
CONF_LOAD_VOLTAGES = "voltages"
CONF_DEMAND = "demand"
CONF_PRIORITY = "priority"
CONF_REACTION = "reaction_s"
CONF_MIN_CHARGE = "min_charge_s"
CONF_EXTRA_A = "extra_a"
CONF_MIN_A = "min_a"
CONF_MAX_A = "max_a"
# A range in W instead of the current range: a heat pump's power limit (#42).
CONF_MIN_W = "min_w"
CONF_MAX_W = "max_w"
# Across windows: once running at least this long on, once stopped this long off (#42).
CONF_MIN_ON = "min_on_s"
CONF_MIN_OFF = "min_off_s"

DEFAULT_LOAD: dict[str, float] = {
    CONF_PRIORITY: 1,
    CONF_REACTION: 90.0,
    CONF_MIN_CHARGE: 300.0,
    CONF_EXTRA_A: 2.0,
    CONF_MIN_A: 6.0,
    CONF_MAX_A: 16.0,
    CONF_MIN_ON: 0.0,
    CONF_MIN_OFF: 0.0,
}

TICK_SECONDS = 5
# A report sensor (the window's sums, a load's power) writes at most this often, and at the
# window's edges: every written change is a recorder row (#95).
REPORT_SECONDS = 30
# A window average that drops this close to the boundary is the meter starting the next
# window: its clock runs a few seconds ahead of Home Assistant's.
ROLLOVER_SECONDS = 15
