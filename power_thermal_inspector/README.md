# Power and Thermal Inspector 0.0.7

Read-only **LinSpectacles** applet for point-in-time Linux power and thermal inspection.

## Views

- **Thermal Zones** — temperatures, mode, trip points, policy and cooling relationships.
- **Cooling Devices** — driver-reported cooling type/state and linked thermal zones.
- **CPU Frequency** — policy CPUs, driver, governor, current frequency and policy/hardware ranges.
- **Power Supplies** — battery/AC/USB supply state, capacity, health and exposed electrical information.
- **Power Caps** — kernel power-cap domains, energy counters and constraints.

## Interface authority

The applet uses the **Interrupts Inspector 0.0.2-r2** implementation as the shell/UI authority: the shared `BaseInspectorTab`, top action row, search/filter row, table inventory, Metadata Details surface, Horizontal/Vertical layout, Options tabs, persistence model and shortcuts.

## Shortcuts

- `F3` — show/hide Metadata Details
- `Ctrl+L` — Horizontal/Vertical layout
- `Shift+F5` — refresh the active inventory
- `Ctrl+/` — Options

## Boundaries

Point-in-time inspection only. No background Monitor is included in this applet. No thermal, governor, cooling, fan, battery-threshold, platform-profile, frequency, power-cap or other kernel/sysfs setting is written.
