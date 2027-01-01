from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.helpers import entity_registry as er

from custom_components.peak_basket.const import DEFAULT_ENTRY_OPTIONS, DEFAULT_LOAD, DOMAIN

from .conftest import EV, GRID, IMPORT, LOAD_NAME, SOURCES, set_sources, setup_entry, value

if TYPE_CHECKING:
    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

CONNECTION: dict[str, Any] = {
    "name": "Peak Basket",
    "profile": "be_flanders",
    "grid_power": GRID,
    "grid_import_energy": IMPORT,
}


async def test_creates_the_connection_with_its_first_load(hass: HomeAssistant) -> None:
    set_sources(hass, 1000, 100.0, 0)
    entry = await setup_entry(hass)
    assert entry.title == "Peak Basket"
    assert entry.version == 2
    assert dict(entry.data) == {
        "profile": "be_flanders",
        "grid_power": GRID,
        "grid_import_energy": IMPORT,
    }
    assert dict(entry.options) == DEFAULT_ENTRY_OPTIONS
    (load,) = entry.subentries.values()
    assert load.subentry_type == "load"
    assert load.title == LOAD_NAME
    assert dict(load.data) == {"load_power": EV, "steer": True, **DEFAULT_LOAD}


async def test_requires_an_energy_source(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "x", "profile": "be_flanders", "grid_power": GRID}
    )
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "no_energy_source"}


async def test_rejects_the_grid_sensor_as_load(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CONNECTION)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": LOAD_NAME, "load_power": GRID}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "load"
    assert result["errors"] == {"load_power": "same_as_grid"}


async def test_options_change_the_connection_and_reload(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to("2026-11-15T03:05:00+00:00")
    set_sources(hass, 1000, 100.0, 0)
    entry = await setup_entry(hass)
    assert float(value(hass, "grid_limit")) == 5400  # fallback: target 5500 - margin 100

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**DEFAULT_ENTRY_OPTIONS, "peak_goal_w": 6000.0, "margin_w": 200.0}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert float(value(hass, "target")) == 6000
    assert float(value(hass, "grid_limit")) == 5800


async def test_add_a_load(hass: HomeAssistant) -> None:
    set_sources(hass, 1000, 100.0, 0)
    hass.states.async_set("sensor.boiler_power", "0", {"unit_of_measurement": "W"})
    entry = await setup_entry(hass)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "load"), context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Boiler", "load_power": "sensor.boiler_power", "priority": 2}
    )
    # Steered by default: the steering comes in a step of its own.
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "steering"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"max_a": 10.0}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    boiler = next(s for s in entry.subentries.values() if s.title == "Boiler")
    assert boiler.data["priority"] == 2
    assert boiler.data["max_a"] == 10.0
    assert boiler.data["min_a"] == DEFAULT_LOAD["min_a"]
    assert boiler.subentry_id in entry.runtime_data.data.loads


async def _add_steered_load(
    hass: HomeAssistant, entry: ConfigEntry, name: str, steering: dict[str, Any]
) -> dict[str, Any]:
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "load"), context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": name, "load_power": "sensor.heat_pump_power"}
    )
    assert result["step_id"] == "steering"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], steering)
    await hass.async_block_till_done()
    return dict(result)


async def test_add_a_load_steered_in_w(hass: HomeAssistant) -> None:
    """A heat pump's range is a power (#42): its minimum and maximum come from it."""
    set_sources(hass, 1000, 100.0, 0)
    hass.states.async_set("sensor.heat_pump_power", "0", {"unit_of_measurement": "W"})
    entry = await setup_entry(hass)

    result = await _add_steered_load(hass, entry, "Heat pump", {"min_w": 400.0, "max_w": 2500.0})
    assert result["type"] is FlowResultType.CREATE_ENTRY

    pump = next(s for s in entry.subentries.values() if s.title == "Heat pump")
    decision = entry.runtime_data.data.loads[pump.subentry_id]
    assert decision.p_load_min_w == 400
    assert decision.p_load_max_w == 2500


@pytest.mark.parametrize(
    "power_range",
    [
        {"min_w": 400.0},
        {"max_w": 2500.0},
        {"min_w": 2500.0, "max_w": 400.0},
    ],
)
async def test_a_power_range_needs_both_ends_in_order(
    hass: HomeAssistant, power_range: dict[str, float]
) -> None:
    set_sources(hass, 1000, 100.0, 0)
    hass.states.async_set("sensor.heat_pump_power", "0", {"unit_of_measurement": "W"})
    entry = await setup_entry(hass)

    result = await _add_steered_load(hass, entry, "Heat pump", power_range)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "power_range"}


async def test_the_first_load_can_be_steered_in_w(hass: HomeAssistant) -> None:
    set_sources(hass, 1000, 100.0, 0)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CONNECTION)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Heat pump", "load_power": EV}
    )
    assert result["step_id"] == "load_steering"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"min_w": 400.0})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "power_range"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"min_w": 400.0, "max_w": 2500.0}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    (load,) = result["result"].subentries.values()
    assert load.data["min_w"] == 400
    assert load.data["max_w"] == 2500


async def test_reconfigure_a_load_to_a_power_range(hass: HomeAssistant) -> None:
    set_sources(hass, 1000, 100.0, 0)
    entry = await setup_entry(hass)
    (load,) = entry.subentries.values()

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "load"),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": load.subentry_id},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Heat pump", "load_power": EV}
    )
    assert result["step_id"] == "reconfigure_steering"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"max_w": 2500.0}
    )
    assert result["errors"] == {"base": "power_range"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"min_w": 400.0, "max_w": 2500.0}
    )
    assert result["type"] is FlowResultType.ABORT
    await hass.async_block_till_done()
    decision = entry.runtime_data.data.loads[load.subentry_id]
    assert decision.p_load_min_w == 400
    assert decision.p_load_max_w == 2500


async def test_a_power_range_starts_above_0_w(hass: HomeAssistant) -> None:
    """A minimum of 0 W would let the engine divide by it in pulse: the form refuses it."""
    set_sources(hass, 1000, 100.0, 0)
    hass.states.async_set("sensor.heat_pump_power", "0", {"unit_of_measurement": "W"})
    entry = await setup_entry(hass)

    with pytest.raises(InvalidData):
        await _add_steered_load(hass, entry, "Heat pump", {"min_w": 0.0, "max_w": 2500.0})


async def test_add_a_load_rejects_the_grid_sensor(hass: HomeAssistant) -> None:
    set_sources(hass, 1000, 100.0, 0)
    entry = await setup_entry(hass)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "load"), context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Oops", "load_power": GRID}
    )
    assert result["errors"] == {"load_power": "same_as_grid"}


async def test_reconfigure_a_load(hass: HomeAssistant) -> None:
    set_sources(hass, 1000, 100.0, 0)
    entry = await setup_entry(hass, {**SOURCES})
    (load,) = entry.subentries.values()

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "load"),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": load.subentry_id},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Car", "load_power": GRID}
    )
    assert result["errors"] == {"load_power": "same_as_grid"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Car", "load_power": EV}
    )
    assert result["step_id"] == "reconfigure_steering"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"reaction_s": 30.0}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    load = entry.subentries[load.subentry_id]
    assert load.title == "Car"
    assert load.data["reaction_s"] == 30.0


async def _reconfigure(
    hass: HomeAssistant, entry: ConfigEntry, fields: dict[str, Any]
) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], fields)
    await hass.async_block_till_done()
    return dict(result)


def _sensor_ids(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, str]:
    registry = er.async_get(hass)
    return {
        e.unique_id: e.entity_id
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }


async def test_reconfigure_adds_a_pv_source(hass: HomeAssistant) -> None:
    set_sources(hass, 1000, 100.0, 0)
    hass.states.async_set("sensor.pv_power", "0", {"unit_of_measurement": "W"})
    entry = await setup_entry(hass)
    before = _sensor_ids(hass, entry)
    assert f"{entry.entry_id}_solar" not in before

    result = await _reconfigure(
        hass,
        entry,
        {"grid_power": GRID, "grid_import_energy": IMPORT, "pv_power": "sensor.pv_power"},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["pv_power"] == "sensor.pv_power"
    assert entry.data["profile"] == "be_flanders"
    after = _sensor_ids(hass, entry)
    assert f"{entry.entry_id}_solar" in after
    # The sensors that were there keep their entity IDs.
    assert {k: v for k, v in after.items() if k in before} == before


async def test_reconfigure_removes_a_pv_source_and_its_sensors(hass: HomeAssistant) -> None:
    set_sources(hass, 1000, 100.0, 0)
    hass.states.async_set("sensor.pv_power", "0", {"unit_of_measurement": "W"})
    entry = await setup_entry(hass, {**SOURCES, "pv_power": "sensor.pv_power"})
    (load,) = entry.subentries
    assert f"{entry.entry_id}_{load}_load_solar" in _sensor_ids(hass, entry)

    await _reconfigure(hass, entry, {"grid_power": GRID, "grid_import_energy": IMPORT})
    assert "pv_power" not in entry.data
    after = _sensor_ids(hass, entry)
    for unique_id in (
        f"{entry.entry_id}_solar",
        f"{entry.entry_id}_house_solar",
        f"{entry.entry_id}_export",
        f"{entry.entry_id}_{load}_load_solar",
    ):
        assert unique_id not in after
    assert f"{entry.entry_id}_{load}_load_grid" in after


async def test_reconfigure_refuses_what_setup_refuses(hass: HomeAssistant) -> None:
    set_sources(hass, 1000, 100.0, 0)
    entry = await setup_entry(hass)
    result = await _reconfigure(hass, entry, {"grid_power": GRID})
    assert result["errors"] == {"base": "no_energy_source"}
    result = await _reconfigure(hass, entry, {"grid_power": EV, "grid_import_energy": IMPORT})
    assert result["errors"] == {"grid_power": "grid_is_a_load"}


def test_demand_comes_first_in_the_steering() -> None:
    """It only means something together with the priority, so it comes right after it."""
    from custom_components.peak_basket.config_flow import STEERING_SCHEMA  # noqa: PLC0415

    keys = [str(key) for key in STEERING_SCHEMA.schema]
    assert keys[0] == "demand"


async def test_add_a_measured_only_load_asks_only_name_power_and_priority(
    hass: HomeAssistant,
) -> None:
    set_sources(hass, 1000, 100.0, 0)
    entry = await setup_entry(hass)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "load"), context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"name": "Heat pump", "load_power": "sensor.hp_power", "priority": 3, "steer": False},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    heat_pump = next(s for s in entry.subentries.values() if s.title == "Heat pump")
    assert dict(heat_pump.data) == {"load_power": "sensor.hp_power", "priority": 3, "steer": False}


async def test_the_first_load_can_be_measured_only(hass: HomeAssistant) -> None:
    set_sources(hass, 1000, 100.0, 0)
    entry = await setup_entry(hass, {**SOURCES, "priority": 1, "steer": False})
    (load,) = entry.subentries.values()
    assert dict(load.data) == {"load_power": EV, "priority": 1, "steer": False}
    assert entry.runtime_data.data.loads == {}
