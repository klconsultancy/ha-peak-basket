"""A heat pump's minimum on and off times hold across windows (#42)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from .conftest import AVERAGE, EV, GRID, SOURCES, setup_entry, tick, value

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant

PUMP = {
    **{k: v for k, v in SOURCES.items() if k != "grid_import_energy"},
    "window_average": AVERAGE,
    "min_w": 400.0,
    "max_w": 2500.0,
    "min_on_s": 1200.0,
    "min_off_s": 360.0,
}


async def _at(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, at: str, house: float, pump: float
) -> None:
    """Report the meter and the pump at ``at``: the window's average is the house's."""
    freezer.move_to(at)
    hass.states.async_set(GRID, str(house + pump), {"unit_of_measurement": "W"})
    hass.states.async_set(EV, str(pump), {"unit_of_measurement": "W"})
    hass.states.async_set(AVERAGE, str(house + pump), {"unit_of_measurement": "W"})
    await tick(hass)


async def test_a_running_pump_is_not_stopped_at_the_next_window(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A house above the goal leaves the pump nothing, but it keeps its minimum (plus the
    pulse headroom) until it has run 20 min, across the window boundary."""
    await _at(hass, freezer, "2026-11-15T03:14:00+00:00", 5800, 400)
    await setup_entry(hass, PUMP)
    await _at(hass, freezer, "2026-11-15T03:15:05+00:00", 5800, 400)
    assert value(hass, "mode") == "pulse_on"
    assert float(value(hass, "allowed_power")) == pytest.approx(600)
    await _at(hass, freezer, "2026-11-15T03:34:05+00:00", 5800, 400)
    assert value(hass, "mode") == "pulse_off"
    assert float(value(hass, "allowed_power")) == 0


async def test_a_stopped_pump_does_not_start_before_its_minimum_off_time(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await _at(hass, freezer, "2026-11-15T03:14:00+00:00", 1000, 0)
    await setup_entry(hass, PUMP)
    # Idle since the start: no stop known, so it may start.
    assert value(hass, "mode") == "continuous"
    await _at(hass, freezer, "2026-11-15T03:14:30+00:00", 1000, 400)
    await _at(hass, freezer, "2026-11-15T03:35:00+00:00", 1000, 400)
    await _at(hass, freezer, "2026-11-15T03:35:10+00:00", 1000, 0)
    assert value(hass, "mode") == "pulse_off"
    assert float(value(hass, "allowed_power")) == 0
    await _at(hass, freezer, "2026-11-15T03:41:05+00:00", 1000, 0)
    assert value(hass, "mode") == "pulse_off"
    await _at(hass, freezer, "2026-11-15T03:41:15+00:00", 1000, 0)
    assert value(hass, "mode") == "continuous"


async def test_a_stale_pump_reading_is_not_a_stop(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A sensor that writes only on a change goes stale while the pump runs steadily: its
    0 W is the safe side for the budget, not a stop that starts the minimum off time."""
    await _at(hass, freezer, "2026-11-15T03:14:00+00:00", 1000, 400)
    await setup_entry(hass, PUMP)
    freezer.move_to("2026-11-15T03:15:30+00:00")
    hass.states.async_set(GRID, "1400", {"unit_of_measurement": "W"})
    hass.states.async_set(AVERAGE, "1400", {"unit_of_measurement": "W"})
    await tick(hass)
    assert value(hass, "mode") == "continuous"
    assert float(value(hass, "allowed_power")) > 0


async def test_a_house_drop_taken_as_the_pump_s_is_not_a_stop(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """The house drops by more than the pump draws while the pump runs, with a full basket:
    the pairing takes the drop as the pump's, down to 0 W, until its sensor reports."""
    await _at(hass, freezer, "2026-11-15T03:14:00+00:00", 5800, 400)
    await setup_entry(hass, PUMP)
    await _at(hass, freezer, "2026-11-15T03:15:05+00:00", 5800, 400)
    freezer.move_to("2026-11-15T03:15:10+00:00")
    hass.states.async_set(GRID, "5000", {"unit_of_measurement": "W"})
    hass.states.async_set(AVERAGE, "5000", {"unit_of_measurement": "W"})
    await tick(hass)
    assert value(hass, "mode") == "pulse_on"
    assert float(value(hass, "allowed_power")) > 0
