# Design

## The problem

Under a capacity tariff you pay for your peak grid import, measured as the average power
over a fixed **window**. In Flanders (Fluvius):

- the meter averages the import per quarter hour, in clock blocks (:00, :15, :30, :45);
- the highest window of the month is the **monthly peak**;
- the bill uses the average of the last 12 monthly peaks, with a minimum of 2.5 kW.

So one high quarter hour weighs on the bill for a year. An EV charger, a heat pump, a boiler
or a home battery easily causes one. Load managers that cap the **instantaneous** power
(EVCC load management, fixed power ceilings, battery "capacity protection") miss that the
bill is about a **window average**: they leave budget unused, or stop a load that would have
fit.

Other regions have similar tariffs with other rules (see [Region profiles](#region-profiles)).

## The basket

Every window is a **basket** with a fixed amount of energy:

```text
basket (Wh) = allowed average power (W) x window length (h)     e.g. 5500 W x 0.25 h = 1375 Wh
```

The tariff is set in power, the basket counts energy, and every name in the UI says which
of the two it is (the vocabulary and its two rules are in [`CONTEXT.md`](../CONTEXT.md)):
the basket is the **window budget** (Wh) of the **peak limit** (W), and the safety margin
(W) keeps a **reserve** (Wh) free.

- The **target** (*Peak limit*) is the highest of the peak already reached this period,
  the configured peak goal and the billed minimum. Up to the peak you pay anyway, import
  is free.
- The **steering limit** (`goal` in the code, never in the UI) is the target minus a
  safety **margin**: the model steers to it.
- The house (not controllable) uses from the basket first; the controllable load gets the
  rest.
- Every window starts with a full basket. What is left does not carry over.

Meter rules, for Flanders:

| What | Behaviour | Consequence |
|---|---|---|
| Phases at the same moment | The meter sums the three phases | The basket counts the total, not per phase |
| Import and export over time | Separate registers (1.8.x, 2.8.x), no netting within a window | Export does not refill the basket |
| Solar used on the spot | Never passes the meter | An extra tap next to the basket, not a bigger basket |

The main fuse (current per phase, instantaneous) is a separate, safety limit, not part of
the bill and not handled here.

### Solar attribution

For display only, solar self-consumption goes to the steered loads first, in priority
order, then to the measured-only loads, in priority order, and the rest to the house
(`model/solar.py`, called with the loads in that order). A measured-only load comes after
every steered one, so adding one changes nothing a steered load shows, just as it changes
nothing the steered loads decide. Then the house carries most of the
grid import, and you see how much the flexible loads leaned on the basket. Physically, and
for the grid operator, it makes no difference.

### Who drew from the basket

Per window the integration publishes what each load drew from the grid and, with a PV
source, from solar, plus the house's share and the export (Wh). Between two evaluations
the coordinator splits the interval with `allocate_solar` and adds the loads' shares up.
An interval counts at the powers reported at its start, and only when they were all known
and it is no longer than the maximum source age, so a gap adds nothing. A PV power that is
missing or stale counts as 0 W, like a load's: an inverter that sleeps at night reports
unavailable, and the loads' grid energy must still count.

The house is the rest, not a sum of its own: **house from grid** (*House – Grid import*) is
the import the meter counted (the connection's *Grid import*) minus what the loads drew from the grid, never below zero, so the two
always add up to the import. **House from solar** (*House – Solar import*) is solar minus export minus what the
loads took from solar.

Export comes from the export register (2.8.x) when one is configured, counted from the
last reading before the window like the import; else from a negative grid power. Solar
sensors exist only with a PV source; the export sensor with a PV source or an export
register.

After a restart the sums the coordinator adds up itself (each load's grid and solar,
solar, and export from grid power) come back when they are from the running window. Each
of these sensors saves its sum with the start of its window as extra restore data, which
Home Assistant takes from the entity when it saves (every 15 minutes and on stop), not from
the last written state: a report sensor's state can be 30 s old (see *Publishing*), its
saved sum is not. A sum saved before 0.2.1 has no extra data and comes back from the last
state and its time, as before. The rest follows from the meter.

## Rules

1. **Every controllable load goes through the basket**, a home battery that charges too.
2. **Decide on measurements, never on status texts.** A load runs when its measured power
   is above 100 W, not when its status says "charging".
3. **Tariff is not engine.** Region rules are data (profiles); the engine is generic.
4. **Windows are clock blocks** of the local clock (Home Assistant's time zone), not a sliding
   average. The hour that repeats when daylight saving time ends has windows of its own.
5. **Missing or stale data gives a safe, lower limit**, never "unlimited".
6. **No API of its own, no required external system.** EVCC is one consumer, not a
   requirement.

## Integration model

Peak Basket talks to no device and no cloud. Everything it needs already exists as entities
from other integrations, and everything it decides is published as entities.

| | |
|---|---|
| Entry | One grid connection: grid power, the window average or the import register, optionally the monthly peak and the meter's phase voltages; the peak goal, margin and maximum source age |
| Subentries | One per load: its power sensor, its priority and whether it is steered; for a steered load, optionally its phase voltages, and its current range (or a power range in W), reaction time, minimum run time and minimum on and off times |
| Output | The connection's device: the peak limit, the basket fields, solar and export. The house's device, under it: its power, its expected import and its grid and solar import. Each load's device: its power, and its grid and solar import; a steered load also its allowed power, grid limit, mode, run minutes and budget available; a measured-only load its expected import. The UI names are in [`CONTEXT.md`](../CONTEXT.md) |
| Manifest | `iot_class: calculated`, `integration_type: service` (an integration card with its own device), no requirements, no credentials |

The connection's device is named by translation ("Grid connection", "Aansluiting"), not
after the entry: Home Assistant lists it under "Devices that don't belong to a sub-entry",
next to one device per load. Every sensor suggests its entity ID, the same in every
language: the suffix is the slug of its English name, `sensor.peak_basket_<suffix>` on the
connection, `sensor.peak_basket_house_<suffix>` on the house and
`sensor.peak_basket_<load>_<suffix>` on a load (`SUFFIXES` in `sensor.py`). `<load>` is the
slug of the load's title when the entity is first registered; a slug that is `house` or
starts with `house_` gets `_load` appended, so no load lands on a house ID or, through
that rule, on another load's. Otherwise Home Assistant appends `_2` on a collision. Home
Assistant uses a suggested ID only at registration: an entity keeps its ID after a rename,
and there is no migration.

A load's device is Peak Basket's own: its sensors are about the basket, and its subentry
owns them. When the load's power sensor belongs to a device, the load's device links to it
(`configuration_url`, `homeassistant://config/devices/device/<id>`), and follows the power
sensor through a Reconfigure: to the new device, or no link for a sensor without one. It
is not `via_device`: that means a device is reached through the other, and Peak Basket
does not talk to the appliance. The area follows events, not the area's current value,
since the registry cannot tell an area never set from one the user cleared: when the link
points to another appliance than before (also when the device is created), the device
takes that appliance's area, or else the power sensor's own, unless it has an area
already. A reload or a restart changes nothing, so an area the user picked or cleared is
kept. The link is what records the appliance: a load's device from before the link (0.1.0
and the rcs up to 0.2.0-rc.3) has none yet, so it gets the link and the area once.

**Loads follow their allowed power.** A load's grid limit counts on the loads after it
to yield and on the load itself to stay within its allowed power. A load that ignores it
draws on top of the budget for the whole window. Steer only loads that something drives
from their allowed power (EVCC, an automation, a push adapter later). Any other consumer,
such as a heat pump you only want to watch, is a **measured-only load** (see
[Several loads](#several-loads)), or simply part of the house.

**Pull first.** The load's allowed power, and the total grid limit, are sensors that any
system reads itself: EVCC (a circuit's dynamic limit from Home Assistant), Node-RED, an
automation, ESPHome. The executing system keeps its own safety logic and its own fallback
when Home Assistant is away. Push adapters (a mapping from the advice to a `number`,
`switch`, `select` or `climate` service call) are planned, never a protocol of their own.

### Sources

- **Units and signs** are normalised at the boundary (`coordinator.py`): W or kW, Wh, kWh
  or MWh. Negative grid power (export) counts as zero import.
- **Used energy in the window.** Preferred is the meter's running window average (DSMR
  1.4.0, "average demand" on HomeWizard), which is the energy so far divided by the window
  length. It must average over the profile's window: the coordinator multiplies it by that
  window's length, so a sensor over another period gives a wrong budget without a
  warning. It is exact, also right after a restart. The meter resets it a second or two after the
  boundary; a value reported before the window started still belongs to the previous
  window and counts as nothing used before the boundary. A reading with a fresh timestamp can still carry
  the previous window (a reader that polls just before the meter resets), so the used
  energy is also capped at what any connection can import since the boundary: the seconds
  into the window times 69 kW (3 x 230 V x 100 A). A meter whose clock runs a few seconds
  ahead resets it before Home Assistant's boundary instead. The meter is what gets billed,
  and within a window the average only grows, so a drop in the last 15 seconds is the meter
  starting the next window: the window keeps its last import until the boundary, so its
  totals and the last seconds' decision stay this window's. A debug log gives the seconds
  left at the first evaluation after the drop: the meter's clock runs at least that far
  ahead. An earlier drop is taken as it
  is. Otherwise the coordinator takes the import
  register's difference since the window start. Its start value is the last fresh reading
  before the boundary; that may count a few seconds of the previous window, which errs on
  the safe side. After a restart mid-window, it reads the register at the window start from
  the recorder; without it, the window falls back. The meter's integration may not have
  written a state yet, so the unit comes with the recorded state, else from the current
  state, else from the entity registry. Without a unit the window falls back too: a kWh
  register taken as Wh would count nearly the whole register as this window's. The export
  register is read the same way, and a window's export above the same 69 kW cap is
  refused: the export then comes from the negative grid power.
  Either reading is as old as its last report (`last_reported`), so the coordinator adds
  the import since then at the grid power (for the average, since the boundary at most). A
  meter such as a HomeWizard writes its power and its average one after the other, every
  5 s: an evaluation on the power alone would see 5 s of import too little, and with an
  idle load near its start that alone was enough to start and stop it. It only adds, the
  safe side, and the next report replaces the estimate.
- **Staleness.** A source older than the configured maximum age counts as unavailable. The
  monthly peak is exempt: it changes rarely.
- **A load's power** that is unavailable or older than the maximum age counts as 0 W, not
  as a reason to fall back. Many sources only write a change, so a load at rest goes stale,
  and waiting for a fresh value would lock it out: it would never start, so it would never
  report. 0 W is the safe side: the load's share counts as house, which leaves the load,
  and every other load, less room. Only the grid power and the used energy must be fresh.
  A negative power (a meter's standby offset) counts as 0 W as well: a load does not
  produce power, and so the engine, the connection's sums and the reserves see the same
  powers.
- **A lagging reading** is not a stale one: a load's sensor that reports every 30 s is
  fresh, but behind a grid power that reports every 5 s. A start or a stop then shows on
  the grid first, and `grid − loads` would take it as a step of the house: a start as a
  house spike (the load is told to stop, and restarts, in a loop), a stop as a house of 0
  W (more room than there is). So each load's reading is paired with the grid power of its
  own moment (`last_reported`, which moves on every write, also of the same value), at
  most the **lag limit** back: 45 s, never more than the maximum age. A grid rise since
  then is the load's, up to what it was allowed on top of its reading at that moment; for
  an idle load only from half its minimum power, since it starts at least at its minimum.
  An idle load takes a rise unless its demand entity is off: with "car plugged in" off, a
  kettle stays the house's. Without a demand entity Peak Basket cannot tell a car about to
  start from no car, so a house rise of half the load's minimum or more counts as the
  load's for up to the lag limit, also with no car. That only moves the split of the
  import over the house and the load, not the basket, which counts the grid; a start taken
  as house would stop the load again, which is the loop this rule is for. A demand entity
  makes the split exact. A grid drop since then is the load's, down to 0 W. The rest is
  the house's, and loads go in priority order, so a step is not taken twice. The anchor
  slides: a reading older than the lag limit is paired with the grid of the lag limit ago,
  so a load whose sensor writes only on a change still starts cleanly (unless its demand
  entity is off), and a real change of the house shows within the lag limit. Without a
  fresh grid power the history starts over, so a reading from before a meter outage is
  never paired with one after it. Limits: a load sensor slower than the lag limit still
  shows its start as house; a measured-only load is allowed nothing, so its start counts
  as house (and its grid import is a little low) until its sensor follows, the safe side;
  and a house rise of half an idle load's minimum or more, while that load may start,
  counts as the load's for up to the lag limit. A charging load takes a house rise up to
  what it may add on top of its reading (a kettle between two charger readings goes to the
  charger for up to the sensor's interval); the basket is not affected, it counts the
  grid, only the split of the import over the house and the load. Each load measures its
  step from its own anchor: exact for one steered load, an approximation for several that
  start together. The load's **Power** sensor shows the paired power.
- **Phase voltages.** Per phase, the load's voltage, then the meter's, then 230 V. A
  voltage of 180 V or less counts as missing. They set the load's minimum (6 A) and maximum
  (16 A) power.
- **A power range.** A load steered in W, such as a heat pump with a power limit
  (a Thermia Genesis: ~400 W in its lowest gear, #42), has a minimum and maximum power of
  its own instead: the current range, its catch-up current and the phase voltages do not
  apply. In the last 300 s it is held at the base, as in the last 90 s. Both ends or
  neither: the config flow refuses one alone, or a minimum above the maximum.

### Several loads

Loads go in priority order, lower first. For a load, the house is the grid import minus
its own power and the power of the loads after it: the loads before it count as house,
the loads after it yield. So the first load gets the whole basket after the house, and a
later load gets what the earlier ones leave unused right now. When an earlier load starts
drawing more, a later one's allowed power drops on the next evaluation.

An earlier load that may start (continuous or pulse on) but does not draw yet (100 W or
less) is invisible to the grid. Its allowed power then counts as house for the loads
after it, a **claim**: otherwise both would count on the same room for up to the reaction
time. But an idle load is not always about to start: a car that is not plugged in, or
full, would keep the loads after it out all day. So a load claims only while it has
demand: with a **demand entity** (a `binary_sensor`, `switch` or `input_boolean` such as
"car plugged in" or "thermostat calls for heat"), while that is not off; without one, for
its reaction time, after which the claim lapses until the load draws or a new window
starts. A load without demand still gets its allowed power, so it can start.

Each load's **grid limit** is the whole grid's: the house (with those claims), the load's
allowed power, and the measured power of the loads after it, which yield. A circuit limit
that compares it with the grid's import then throttles the loads that yield first, not
this one. In fallback the loads that yield count as house, so that all of them stay
within the steering limit. A load whose power
is unknown counts as 0 W, see below.

The connection's own figures (house power, used, remaining, the house's expected import)
take every load out of the house. Every load also publishes its power as the model uses it:
missing, stale or negative counts as 0 W.

A **measured-only load** (*Steer this load* off) is not steered: it gets no allowed power,
grid limit, mode, run minutes or budget, only its power, its grid and solar import, so the
basket's history shows its share, and an **expected import** (`load_reserve`, `model/reserve.py`):
its grid share times the time left, out of what remains after the house's expected import,
in priority order. Only grid
import comes out of the basket, so the measured loads together project the difference
between the first steered load's house (`grid − Σ steered`) and the connection's
(`grid − Σ all loads`), each at least 0: their power without solar, less when solar
covers part of them. Each gets at most its own power. A steered load's
room already leaves that out (the load is house to it), but the house's expected import
does not hold it, so without it the stack would stop short of what remains by the
measured loads' expected use. For every steered load it is house, whatever its priority: it
does not yield, and it never claims. Its priority only orders the measured-only loads
among themselves for the solar attribution. The connection's figures take it out of the
house like any load. Its subentry holds only its power sensor and priority; steering it
later through Reconfigure adds the steering sensors next to the import sensors, under the
same unique IDs, so the entity IDs stay; its expected import goes, since its room then
covers it.

## The model

Every evaluation (on each grid-power update, and at least every 5 s):

```text
house  = max(grid - load, 0)
t      = seconds into the window,  rest = window - t
goal   = target - margin
e_rest = goal x window - used energy           # J left in the basket
p_avg  = e_rest / max(rest, 1)                 # average allowed for the rest of the window
p_min  = 6 A x sum(V),  p_max = 16 A x sum(V)   # or the load's power range in W
house_mode = max(house, highest house of this load's last 30 s)   # decides the mode only

if p_avg - house_mode >= p_min + 200:          # CONTINUOUS
    limit = min(p_avg, house + p_max)
    base  = max(goal, house + p_min + 200)
    last 300 s: limit <= base + extra_a x sum(V)   # no sprint at the end; 0 for a power range
    last 90 s:  limit <= base
else:                                          # PULSE
    e_load    = e_rest - house_mode x rest
    p_load    = max(load, p_min)
    threshold = p_load x (reaction + (0 if load > 100 W else min_charge_time))
    threshold += 200 x rest                    if the previous mode was pulse off
    on:  limit = house + p_min + 200           when e_load > threshold
    off: limit = house
```

The **continuous boundary** is the load's minimum plus the pulse headroom, the power pulse
on gives. Continuous never offers the load less than pulse on: a charger held at its bare
minimum can stop, as EVCC does when the measured voltages put 6 A below its own 6 A ×
230 V. On the boundary `p_avg = house + p_min + 200`, so continuous's limit is exactly
pulse on's, and crossing the boundary either way does not move the limit; the mode may
follow the house there without a consumer seeing it. With room for the minimum but not
the headroom the load pulses instead of running through: pulse on asks a little more than
the room, so it stops about the reaction time before the window ends. That costs a little
energy; a limit below what the charger accepts would make it stop and restart instead.
The caps in the last 300 s use the same base, `house + p_min + 200` when that is above the
goal, so the window's last 90 s never offer less than pulse on either; the limit stays at
most `p_avg`, so the budget still holds.

The pulse threshold has a band: an idle load waiting
for its start with a steady house keeps `e_load` almost constant (the house's use and its
reserve shrink alike), so it can sit on the threshold for minutes, and the house's noise
moves `e_load` by the noise times the time left. Each crossing turns the grid limit from
the house to `house + p_min + 200` and back, and a consumer without a start delay would
start and stop on it. Stopping stays immediate, the safe side; from pulse off, pulse on
needs the house the pulse headroom below the start. As a power, the band holds whatever
the time left. The previous mode is an input (`previous_mode`), so the model stays pure;
without it (the first evaluation, after fallback) the threshold is plain.

The bands absorb noise, not an appliance that cycles: a hob stepping 1.1 kW up and down
every 5 s goes right through 200 W. So the **mode** is decided on the highest house of
the last 30 s (`house_recent_s`), the **limit** on the house of now. A rise takes the mode
down at once, because the house of now is part of that maximum; the mode goes up only once
the higher house has not occurred for 30 s, about what a consumer needs to act on a higher
limit anyway (EVCC: ~20 s plus its cache). Pulse on's limit `house + p_min + 200` keeps
following the appliance's phases, so the load's room stays `p_min + 200` while the house
cycles. The coordinator keeps, per load, the house each evaluation saw (`house_w`, the
loads before it and their claims included; a fallback without a house does not count)
and passes the maximum as `house_recent_w`; `None` decides on the house of now, as the
Jinja macro does. The cost:

- a spike, a kettle for 5 s, can stop a pulsing load as before (it lowers `e_load` by the
  spike times the time left), and the load comes back after 30 s at the earliest, and
  only past the start band;
- while a recent spike holds continuous off, the load is in pulse at pulse on's limit, so
  a load running above its minimum is held at its minimum plus 200 W for 30 s after every
  spike, even with plenty of budget;
- a load before it that pulses, or a claim that ends, holds a later load down for 30 s too:
  the safe side;
- while an appliance cycles, the load leaves some of the budget unused.

### Minimum on and off times

The minimum run time is about the window: a load starts in pulse only with budget for at
least that long. A compressor also cares about what happens at the window's edge: stopping
at every boundary costs a start restriction (a Thermia Genesis: 300 s, #42) and wear. So a
load can have a **minimum on time** and a **minimum off time** (`min_on_s`, `min_off_s`,
0 by default, so an EV's decision is as before). Both run across windows, on the load's
measured power (above 100 W is running):

- running, and on for less than its minimum on time, a load that the decision would put in
  pulse off stays in pulse on, at `house + p_min + 200`. That power then draws on the
  basket like the house: a window whose house is high can go over the goal by it. It is the
  price of not stopping the compressor, and the user's choice by setting the time;
- stopped less than its minimum off time ago, a load gets pulse off, whatever the budget.
  It claims nothing then, so the loads after it get its room.

The coordinator keeps, per steered load, whether it runs and since when (`on_s`, `off_s`
in `ModelInput`, so the model stays pure). It decides that on the load's own fresh
reading, not on the power the budget counts: a stale reading counts as 0 W there, and the
pairing can take a house drop as the load's, but neither is a stop. A missing or stale
reading keeps the last state. A load running at start-up counts as started
then, the safe side for a compressor; one idle at start-up has no known stop, so it may
start. A reload starts over the same way.

The output is the total grid limit (`limit`), the load's allowed power (`limit - house`),
the minutes the load can still run, and the basket fields:

- **remaining** (*Budget left*) = `e_rest`, may be negative when the window is over budget;
- **house reserve** (*Expected import*) = the house's expected use until the window ends,
  at most what remains;
- **load room** (*Budget available*) = `e_load`, at least zero.

With the margin's **reserve** (*Reserve*, `margin_wh`), one window reads: grid import +
expected import (house, measured-only loads) + budget available (first steered load) +
reserve = window budget.

Without the grid power, the load power or the used energy, the model falls back to a
static circuit at the steering limit: the load may use `goal - house`, or nothing when the house is
unknown.

### Publishing

Every published change is a row in the recorder, and a meter can report every second. So
powers are published rounded down to 10 W (never above the model's value), energies to
1 Wh and minutes to whole minutes. The model runs on every grid-power update, but the
sensors change at most once per 5 s tick, except when the mode changes or the grid limit
or the load's allowed power goes down: those are published at once.

What a sensor is for decides how often it writes. The **control** sensors (allowed power,
grid limit, mode, peak limit, and the house's power, the model's input that most of the
diagnosis runs on) write on every published evaluation. The **report** sensors (the
window's energy sums, a load's power, the minutes left, the budget available) write at
most every 30 s (`REPORT_SECONDS`), and also:

- in the window's last 5 s tick, so the last row before the reset is the window's total;
- on the first evaluation of a new window, so its reset to about 0 is a row;
- when the value goes unknown or comes back.

Between writes the state, which every reader sees (automations, templates, a dashboard
tile of the budget left) and the recorder stores, keeps the last written value, up to
30 s old; only the entity's own value and its saved restore data are current. Nothing
steers on these sensors, so that is the price: report rows drop about sixfold, and their
history has a point every 30 s, with exact per-window totals. A sensor states its kind where it is defined
(`report=True`); without the flag it is control, the safe side. An evaluation stalled
across the boundary (a restart, a slow recorder) lets no tick land in the window's last
5 s, so that window's final value is not written: rare, and the same loss as before.

**Start-up.** Right after a Home Assistant restart the meter's integration may not have
written a state yet. The fallback would then publish 0 W allowed power, which stops a load
that was running (and some cars do not resume). So until the grid power and the window
average (or import counter) have a fresh state, the sensors stay unavailable and a
consumer uses its own safe default, such as the `//` value of EVCC's `jq`. The first
evaluation with the meter is published at once. A meter still missing after the maximum
age gives the fallback, as it does when one goes missing while running. A missing start
value of the import counter is not a missing meter: that window falls back at once.
Freshness is the test, so a source whose integration restores its last state at start-up
(a template or restore sensor) counts as reported before the meter really has.

`tests/test_jinja_parity.py` holds the model to the Jinja template it was ported from:
6480 cases rendered by Home Assistant itself. The model departs from it in two places, the
continuous boundary and the base of the last 300 s's caps (both the pulse headroom above
the template's); the test states both and counts the cases, so the fixture stays the
template's output.

### Tunables

| Parameter | Default | Why |
|---|---|---|
| Margin | 100 W | Absorbs measurement and timing errors |
| Reaction time | 90 s | From a lower limit to the load actually dropping (EVCC: ~20 s plus a 30 s cache) |
| Minimum run time | 300 s | Fewer starts and stops; some cars do not always resume after a long pause |
| Minimum on and off time | 0 s | A compressor's wear and start restriction; across windows (see *Minimum on and off times*) |
| Extra current | 2 A | Damps catching up in the last 5 minutes |
| House hold (`house_recent_s`, not in the options) | 30 s | A higher house holds the mode down this long, so a cycling appliance does not flip it |

### Known behaviour

- A house base load of about 1.0 to 1.4 kW at night sits right on the edge between
  continuous and pulse, so accurate voltages and margin matter.
- Under a 5.5 kW target and a 1.65 kW house load, pulse mode keeps the load running about
  85 % of the time, where a fixed circuit stops it for the whole window.
- Some cars do not resume charging after a long period without power: worth a
  notification.

## Region profiles

What differs per region (to be verified per grid operator):

| | Flanders | Elsewhere |
|---|---|---|
| Window | 15 min, clock blocks | Sweden, Norway: 60 min |
| Peak per month | the highest window | Sweden: average of the 2 or 3 highest hours; Norway: of the 3 highest hours on different days |
| Over months | average of 12 months | often per month |
| When it counts | always | Sweden: often weekdays, daytime, winter; Wallonia and the Netherlands (planned): weighted time blocks |
| Minimum | 2.5 kW | differs, or none |

What stays the same: the basket is the allowed power times the window length, and the
engine (continuous, pulse, reserve, room) works for any window. A profile supplies the
window length, the billed minimum and, later, the allowed power per moment and the peak
rule that sets the target. Only exotic peak rules ("3 different days") need code.

## Prior art

| Project | What | Difference |
|---|---|---|
| hass-peaq / Peaqev | EV charging under a dynamic monthly peak and spot price | EV only, hourly, a fixed set of chargers; CC BY-NC-ND, so not forkable |
| Marstek Venus Energy Manager | Marstek batteries over Modbus, capacity protection | Batteries only, instantaneous limit, talks to the hardware |
| node-red-contrib-effekttariff | Node-RED, Victron inverter current limit per window | Victron and Node-RED, experimental |

What sets Peak Basket apart: an exact window budget with prediction (continuous and pulse),
loads with priority and solar attribution, region profiles, no hardware of its own
(pull-first), and a permissive license.

## Roadmap

1. Load kinds beyond a current or power range: on/off (a boiler), and a heat pump's
   minimum run and off times across windows, no pulsing, a fallback at its minimum and its
   start ramp (#42).
2. Push adapters through Home Assistant services.
3. Profiles for other regions, and the 12-month target strategy.
4. A Lovelace card: the window budget as a stacked bar (grid import, expected import,
   budget available, reserve), with solar beside it.
