# Peak Basket for Home Assistant

A Home Assistant integration that keeps your grid import within a **capacity-tariff** budget
per metering window, and tells controllable loads, such as an EV charger, how much power they
may draw right now.

> **Status:** early development, in release candidates. The first region is Belgium –
> Flanders (15-minute windows, monthly peak, 2.5 kW minimum).

## How it works

The tariff is set in **power**, the basket counts **energy**: a peak is an average power
over the window (W), and over the window that average is a **window budget** (Wh). A peak
goal of 5 500 W over 15 minutes is a window budget of 1 375 Wh; a safety margin of 100 W is
a **reserve** of 25 Wh. Every name in Peak Basket says which of the two it is: power,
peak and limit are W; budget, import, production, export and reserve are Wh.

A capacity tariff bills the **average** import over a fixed window (a quarter hour in
Flanders), not the instantaneous power. A fixed power cap wastes that: it leaves budget unused
in a quiet window, and stops the charger when the average would still have fit.

Peak Basket treats every window as a **basket** of energy, the window budget. The house
takes from it first, the reserve stays in it, and your loads get the rest. Within a window:
grid import so far + expected import (house, measured-only loads) + budget available (first
steered load) + reserve = window budget.

| Mode | When | The load may draw |
|---|---|---|
| **Continuous** | The budget left covers at least the load's minimum power plus 200 W until the window ends | Up to what keeps the window's average at the peak limit minus the safety margin |
| **Pulse – on** | Not enough for that, but enough for a burst at minimum power | Its minimum power plus 200 W, for as long as the budget lasts |
| **Pulse – off** | The budget for this window is used up | Nothing: only the house fits |
| **Safe mode** | A source is missing or too old | A static limit at the peak limit minus the safety margin, never "unlimited" |

The next window starts with a full basket. The design, the model and the rules are in
[docs/design.md](docs/design.md).

It talks to no device. It reads entities you already have and publishes sensors; EVCC,
Node-RED, ESPHome or an automation reads them and drives the load, with its own safety logic.

## Requirements

- Home Assistant 2026.10 or later.
- The **grid power** (import positive), for example from a P1 meter.
- The meter's **running window average** (DSMR 1.4.0, "average demand" on HomeWizard), or
  else an **import energy counter**. The average must cover the region's window (15 minutes
  in Flanders) and drop back to about 0 at every window start: a 5-minute or an hourly
  average gives a wrong budget without a warning.
- For each load: its **power** sensor. A steered load must follow the **Allowed power**
  Peak Basket gives it; a load that is only measured need not (see
  [Several loads](#several-loads)).

Optional: the monthly peak, the phase voltages of the meter and of each load, the solar
power (your inverter), and the export counter.

## Installation

Peak Basket is a custom repository. From Home Assistant 2026.11 it installs through the
built-in **Marketplace**; on 2026.10 through [HACS](https://hacs.xyz/). Both install the
same release zip.

### Marketplace (Home Assistant 2026.11 and later)

1. Go to **Settings → Marketplace** and select **Add from link** in the upper-right corner.
2. Under **GitHub link**, enter `klconsultancy/ha-peak-basket` and select **Add**. The first
   time, the Marketplace asks you to connect a GitHub account: select **Continue**, enter
   the code it shows on GitHub, and approve.
3. Select Peak Basket in the list, install it and restart Home Assistant.

Release candidates are pre-releases, which the Marketplace does not offer by default. To
get them: **Settings → Devices & services → Marketplace**, open Peak Basket's device page,
enable the **Pre-release** entity (it is disabled by default) and turn it on.

A HACS install moves to the Marketplace by itself on the first start of 2026.11.

### HACS (Home Assistant 2026.10)

1. In HACS, open the menu (⋮) → **Custom repositories**.
2. Add `https://github.com/klconsultancy/ha-peak-basket` with the type **Integration**.
3. Release candidates are pre-releases: turn on **Show beta versions** for Peak Basket.
4. Download it and restart Home Assistant.

## Configuration

1. **Settings → Devices & services → Add integration → Peak Basket.**
2. **The grid connection:** the tariff region and the meter's sensors. Prefer the window
   average over the import counter: it is exact, also right after a restart.
3. **The first load,** such as the EV charger: its power sensor, its priority and whether
   Peak Basket steers it. A steered load then asks how: its phase voltages (per phase the
   load's voltage is used, else the meter's, else 230 V), its current range, its reaction
   time and its minimum run time. A load steered in W instead, such as a heat pump with a
   power limit, fills in its **minimum** and **maximum power**: the current range, the
   catch-up current and the phase voltages then do not apply. A compressor that must not
   start and stop at every window's edge gets a **minimum on time** and a **minimum off
   time**: they run across windows (0, the default, is none). **Wants power** is recommended for a charger, such as
   `binary_sensor.<charger>_connected`: without it, a rise in the house's power while the
   charger is idle can count as the charger's for up to 45 s, also with no car (only the
   split of the import, not the basket). With more than one load it also decides who
   keeps budget: see [Several loads](#several-loads).
4. **More loads:** **Add load** on the Peak Basket page. **Reconfigure** on a load changes it,
   also from only measured to steered and back: its entity IDs stay.
   **Reconfigure** on the Peak Basket entry changes the grid connection's sensors, such as
   adding a PV source or an export counter later: the loads, the entity IDs and the history
   stay, and the sensors of a source you remove go with it. The region cannot change.
5. **Configure** on the grid connection sets:

| Option | Default | Meaning |
|---|---|---|
| Peak goal | 5500 W | The window average you allow: 5 500 W over 15 minutes is a window budget of 1 375 Wh. The peak limit is the highest of this goal, the monthly peak reached so far and the region's minimum: up to those, a window costs nothing extra. |
| Safety margin | 100 W | Kept free in every window for measurement and timing errors: over the window, the **Reserve** (100 W over 15 minutes is 25 Wh). |
| Maximum age of a reading | 60 s | An older reading of the grid power, the window average or the import counter counts as missing and puts the loads in safe mode. A load's or the inverter's power that is missing or too old counts as 0 W instead, so a load at rest can still start. |

### Several loads

Each load has a **priority**, lower first. A load gets what the loads before it leave
unused, and the loads after it yield to it.

A load that may start but does not draw anything yet is invisible on the meter, so Peak
Basket keeps its budget free for a while: the loads after it cannot take it. **Wants power**
(optional, per load) says how long. It is an entity that is on while the load wants power:

- a charger's "vehicle connected" or "plug" binary sensor, such as the one the Phoenix
  Contact CHARX or EVCC integration has per connector or loadpoint;
- a thermostat or heat pump that calls for heat.

While it is on, the budget stays reserved even if the load draws nothing yet; while it is
off, the load can still start, but the loads after it may use its budget, and its start
counts as house until its power sensor follows (so keep the entity accurate). Without it, the
reservation lasts the load's reaction time. So a car that is not plugged in does not keep
a boiler after it out all day.

Steer only loads that follow their **Allowed power**: a load that keeps drawing on top of
it takes budget the others were promised.

A consumer you cannot steer, such as a heat pump that reports its power but cannot follow
an allowed power, can still be added with **Steer this load** off: it is then **only
measured**. You only give its name, power sensor and priority, and it gets only **Power**,
**Grid import**, **Solar import** (with solar power) and **Expected import**, so you see its
share of the basket. For the steered loads it counts as house, wherever its priority puts
it: it does not yield and never reserves budget. Solar goes to the steered loads first, then to the loads only
measured (in priority order), then to the house. Turn **Steer this load** on later with
**Reconfigure**: the steering sensors take the place of **Expected import**, and the other
sensors keep their entity IDs.

Consumers you do not add at all are part of the **house**: everything the connection uses
that Peak Basket does not measure separately.

## Sensors

Peak Basket names what each part of the connection drew the same way: **Grid import** and
**Solar import** ("Afname net" and "Afname zon" in Dutch), on the connection, on the house
and on every load.

On the **Grid connection** device ("Aansluiting" in Dutch):

| Sensor | Entity ID | Meaning |
|---|---|---|
| Peak limit | `sensor.peak_basket_peak_limit` | The highest of the peak goal, the monthly peak and the region's minimum: the window average not to pass (W) |
| Window budget | `sensor.peak_basket_window_budget` | Peak limit × window length (Wh) |
| Grid import | `sensor.peak_basket_grid_import` | What the whole connection imported this window so far (Wh) |
| Budget left | `sensor.peak_basket_budget_left` | What it may still import this window, the reserve kept (Wh) |
| Reserve | `sensor.peak_basket_reserve` | The safety margin × window length, kept free (Wh; diagnostic) |
| Solar production | `sensor.peak_basket_solar_production` | With solar power: this window's solar production (Wh) |
| Export | `sensor.peak_basket_export` | With solar power or an export counter: exported this window (Wh) |

On the **House** device ("Huis"): everything the connection uses that Peak Basket does not
steer. It is always there and needs no configuration.

| Sensor | Entity ID | Meaning |
|---|---|---|
| Power | `sensor.peak_basket_house_power` | The grid import without the loads (W) |
| Grid import | `sensor.peak_basket_house_grid_import` | The house's share of the connection's **Grid import** (Wh) |
| Solar import | `sensor.peak_basket_house_solar_import` | With solar power: the house's share of the solar production (Wh) |
| Expected import | `sensor.peak_basket_house_expected_import` | What the house will still draw from the grid until the window ends, at its current power (Wh; diagnostic) |

On **each load's** device, named after the load. When the load's power sensor belongs to a
device, such as the charger or the heat pump, the load's device links to it. It takes that
device's area when the link is made: when the load is added, when Reconfigure points it at
another device, and once after updating from a version without the link. Not when it has
an area already, and not on a restart: an area you set or cleared yourself stays.

| Sensor | Entity ID (load "EV charger") | Meaning |
|---|---|---|
| **Power** | `sensor.peak_basket_ev_charger_power` | The load's power as Peak Basket uses it (W): missing, too old or negative counts as 0 W |
| **Allowed power** | `sensor.peak_basket_ev_charger_allowed_power` | The power the load may draw now (W): **the one to steer on** |
| **Grid limit** | `sensor.peak_basket_ev_charger_grid_limit` | The total import allowed now, an instantaneous power: the house, this load, and the loads after it (W). For a circuit limit, such as EVCC's. Not the peak limit, which is a window average |
| **Mode** | `sensor.peak_basket_ev_charger_mode` | Continuous, pulse – on, pulse – off, or safe mode |
| **Run minutes left** | `sensor.peak_basket_ev_charger_run_minutes_left` | How long the load can still run in this window |
| **Budget available** | `sensor.peak_basket_ev_charger_budget_available` | What is left of the budget for this load in this window (Wh) |
| **Grid import**, **Solar import** | `sensor.peak_basket_ev_charger_grid_import`, `…_solar_import` | What this load drew this window (Wh); solar only with solar power |

A load that is only measured has **Power**, **Grid import**, **Solar import** and **Expected
import** (`…_expected_import`): what it will still draw from the grid until the window ends
at its current power (solar excluded), out of what the house leaves (Wh). The steered
loads' **Budget available** already leaves that room, so per window the house's and every
measured-only load's **Expected import** and the first steered load's **Budget available**
add up to the connection's **Budget left**.

Every entity ID is the slug of the sensor's English name, the same in every language:
`sensor.peak_basket_<name>` on the connection, `sensor.peak_basket_house_<name>` on the
house, and `sensor.peak_basket_<load>_<name>` on a load, where `<load>` is the load's name
when you add it. A load named "House" or "House …" gets `_load` after it
(`sensor.peak_basket_house_load_power`), so it never takes a house ID. Home Assistant
chooses an entity ID only once: a load you rename, or a sensor you gave another ID, keeps
the one it has.

**Coming from a release candidate of 0.2.0 or from 0.1.0?** Your sensors keep their old
entity IDs; only their names change. To use the new IDs, rename them by hand in **Settings
→ Entities** (select the sensor, ⚙, **Entity ID**), and update your dashboards and EVCC.
Note that **Reserve** now means the safety margin in energy: in 0.1.0 it was what the house
would still draw, now **Expected import**, so your old house reserve entity shows the name
*Expected import*.

Every window's energy sensors start from zero; the value just before the reset is the
window's total. Per window:

- the connection's **Grid import** = the house's **Grid import** + every load's **Grid
  import**;
- **Solar production** = the house's **Solar import** + every load's **Solar import** +
  **Export**.

Solar counts for the steered loads first, in priority order, then for the loads that are
only measured, in priority order, then for the house.

## Using it

### EVCC

Give the root circuit a dynamic limit read from the charger load's **Grid limit**, keep a
static fallback, and charge in **fast** mode, so the circuit is the only brake. Set both
fallbacks to your peak goal:

```yaml
circuits:
  - name: main
    title: Grid connection
    maxPower: 5500 # peak goal; used when Home Assistant cannot be reached
    meter: grid # the limit then applies to the whole import
    GetMaxPower:
      source: http
      uri: http://homeassistant.local:8123/api/states/sensor.peak_basket_ev_charger_grid_limit
      headers:
        - Authorization: Bearer <long-lived access token>
      # peak goal; used while the sensor is unavailable or unknown
      jq: (.state | tonumber?) // 5500
      cache: 30s

loadpoints:
  - title: Driveway
    circuit: main
    # charger, vehicle, ...
```

The `cache` and EVCC's own reaction add up to the load's **reaction time** (90 s by
default): lower it only when you have measured shorter.

### Other consumers

Read **Allowed power** and turn it into the load's setpoint, for example a charging
current of `allowed power ÷ (voltage × phases)`, rounded down. Stop the load in
**Pulse – off**, and choose your own safe state for **Safe mode**.

### A history of who drew from the basket

Until Peak Basket has its own cards, [apexcharts-card](https://github.com/RomRider/apexcharts-card)
can stack the energy sensors per window. Replace the load's entity IDs with yours:

```yaml
type: custom:apexcharts-card
header:
  show: true
  title: Basket per quarter hour
graph_span: 12h
stacked: true
apex_config:
  chart:
    stacked: true
    stackOnlyBar: false
  legend:
    onItemClick:
      toggleDataSeries: false
  yaxis:
    - decimalsInFloat: 0
      title:
        text: Wh
series:
  - entity: sensor.peak_basket_house_grid_import
    name: House (grid)
    type: column
    extend_to: false
    group_by: { duration: 15min, func: last, fill: zero }
  - entity: sensor.peak_basket_ev_charger_grid_import
    name: EV charger (grid)
    type: column
    extend_to: false
    group_by: { duration: 15min, func: last, fill: zero }
  - entity: sensor.peak_basket_ev_charger_solar_import
    name: EV charger (solar)
    type: column
    extend_to: false
    group_by: { duration: 15min, func: last, fill: zero }
```

What took trial and error with apexcharts-card 2.2.3:

- Give no series a `yaxis_id`: series on named axes do not stack. Set the one axis in
  `apex_config.yaxis`.
- Set both `stacked: true` and `apex_config.chart.stacked: true`, with `stackOnlyBar:
  false`, and only `column` series.
- Use `extend_to: false` and `group_by: { duration: 15min, func: last, fill: zero }` on
  every series, or the bars shift or turn thin.
- Turn legend toggling off (`toggleDataSeries: false`): with stacked, nearly empty series,
  hiding one hides other layers too.

## Troubleshooting

| You see | Check |
|---|---|
| **Mode** is **Safe mode** | The grid power and the window average (or import counter) must be available and younger than the maximum age of a reading. Some sources only report a change: raise the maximum age, or pick a sensor that reports regularly. |
| The sensors are **unavailable** for a few seconds after a restart | That is on purpose: the meter has not reported yet, and its fallback would tell the load 0 W. Your consumer uses its own default (EVCC the `//` value of its `jq`). After the maximum age of a reading without the meter, Peak Basket goes to **Safe mode**. |
| The connection's **Grid import** does not drop to about 0 at a window start | The window average sensor does not cover the region's window. Use the meter's quarter-hour average, or the import counter. |
| **Window budget** never changes | That is right: it changes only when the peak goal changes, or when the monthly peak passes it. Watch **Grid import** and **Budget left**. |
| The load stops right after it starts, and starts again | Its power sensor may be slower than 45 s: a start then shows as house until the sensor follows. Pick a sensor that reports more often. A sensor up to 45 s behind the grid power is fine: Peak Basket counts a step on the grid as the load's until its sensor catches up, so the load's **Power** can briefly differ from its own sensor. Give a charger a **Wants power** entity (such as `binary_sensor.<charger>_connected`): then a rise while no car is plugged in is always the house's, not the charger's. |
| The load stops at the end of every window | **Pulse – off** means the budget is used up. Lower the house load at that time, or raise the peak goal. |

## Reporting a problem

Open an [issue](https://github.com/klconsultancy/ha-peak-basket/issues) with what happened,
the sensors you picked and their units. Report security issues privately as described in
[SECURITY.md](SECURITY.md).

## Disclaimer

Peak Basket estimates; your grid operator's meter decides. Use it at your own risk.

## License

[MIT](LICENSE)
