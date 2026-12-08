# Power and Thermal Inspector

**Expose. Explore. Explain.**

Power and Thermal Inspector is a point-in-time, read-only view of Linux thermal zones, cooling devices, CPU-frequency policies, power supplies and kernel power-cap domains.

Current release: **0.0.7**

Repository: <https://github.com/linspectacles/power-thermal-inspector>

<p align="center">
  <a href="https://github.com/linspectacles/linspectacles/blob/main/screenshots/applets/power-thermal-inspector.png">
    <img
      src="https://raw.githubusercontent.com/linspectacles/linspectacles/main/screenshots/applets/power-thermal-inspector.png"
      alt="Power and Thermal Inspector screenshot"
      width="900"
    >
  </a>
</p>

## Overview

Power and Thermal Inspector reads the kernel interfaces already exposed through sysfs and presents them as five focused inventories. Values are snapshots: they remain unchanged until Refresh is requested.

The applet intentionally does **not** include a background monitor. Its job is to inspect current power/thermal state and relationships without becoming a tuning or fan-control utility.

## Highlights

- **Thermal Zones** with temperature, mode, trip points, policy and cooling relationships.
- **Cooling Devices** with driver-reported type, current/max state and linked thermal zones.
- **CPU Frequency** policies with related CPUs, driver, governor, current frequency and policy/hardware ranges.
- **Power Supplies** covering battery, AC, USB and other exposed supply types.
- Supply capacity, status, health, online state and available electrical attributes.
- **Power Caps** with domain enablement, cumulative energy counters and exposed constraints.
- Optional hardware-monitor and ACPI platform-profile context where the system exposes it.
- Search and view-specific filtering with persistent columns/sort/layout.
- Metadata Details keeps raw source context available alongside formatted values.
- No setting writes and no background sampling.

## Data sources and acquisition

### Thermal Zones and Cooling Devices

Primary source is `/sys/class/thermal`, including `thermal_zone*` and `cooling_device*` interfaces. Relationships, trip points and policies are shown only when exported by the kernel/driver.

### CPU Frequency

`/sys/devices/system/cpu/cpufreq/policy*` provides policy CPUs, driver, governor, current frequency and available policy/hardware ranges where exposed.

### Power Supplies

`/sys/class/power_supply/*` supplies battery, AC, USB and related state. Electrical fields vary by device and driver; the applet reports what the kernel provides rather than requiring a fixed battery schema.

### Power Caps

`/sys/class/powercap/*` provides power-cap domain state, cumulative energy counters and constraints.

Optional context can come from `/sys/class/hwmon/*` and `/sys/firmware/acpi/platform_profile*` when present.

## Interface

The View selector switches between the five inventories. Search/filter controls, sortable table, Metadata Details, Horizontal/Vertical layout and Options follow the common LinSpectacles shell. Export can include selected views in Plain Text, CSV, JSON or Markdown.

## Read-only and scope boundaries

The applet does not write governors, frequency limits, thermal trip points, cooling states, fan settings, battery thresholds, platform profiles, power-cap constraints or any other sysfs control.

## Useful keyboard shortcuts

| Command | Shortcut |
| --- | --- |
| Show / hide Metadata Details | `F3` |
| Toggle Horizontal / Vertical details layout | `Ctrl+L` |
| Refresh active inventory / snapshot | `Shift+F5` |
| Options | `Ctrl+/` |

The in-application interface remains authoritative for context-specific actions that do not have a global shortcut.

## Running from source

The current source is directly runnable on Linux. Runtime requirements are deliberately kept separate from distribution packaging:

- Python 3.
- PyQt6 for the graphical interface.
- Linux with the relevant sysfs class/device interfaces; individual views can be empty when the platform does not expose that subsystem.

A local virtual environment is a straightforward way to run the applet without installing its Python GUI dependency into the system Python environment:

The standalone launcher imports the `linspectacles_power_thermal_inspector` package. If your extracted source folder has a different name (for example, `power-thermal-inspector-main` after downloading from GitHub), rename it to `linspectacles_power_thermal_inspector` first. Run the following commands from its parent directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install PyQt6
python3 linspectacles_power_thermal_inspector/standalone.py
```

If PyQt6 is already provided by the Python environment you intend to use, the virtual-environment step is optional.

The standalone launcher is the canonical direct source entrypoint in this source package.

## LinSpectacles Hub

This applet can run independently, but it can also be installed and used inside **[LinSpectacles Hub](https://github.com/linspectacles/linspectacles-hub)**.

LinSpectacles Hub is the optional workbench for the LinSpectacles applet family. It provides shared applet discovery, navigation and management while each inspector remains independently runnable.

To install a portable or user applet through the Hub, open **Configuration... → Applets** and add the applet ZIP. Once discovered, the applet can be enabled and opened from the Hub navigation.

System-installed applets are discovered by the Hub from its system applet store and remain managed by the system package manager.

## Source layout and LinSpectacles integration

The applet source is contained in:

```text
linspectacles_power_thermal_inspector/
├── __init__.py
├── applet.json
├── LICENSE
├── README.md
├── standalone.py
└── power_thermal_inspector/
    ├── __init__.py
    ├── _support.py
    ├── applet.py
    ├── icon.png
    ├── power_thermal_data.py
    └── README.md
```

`applet.json` provides the LinSpectacles applet identity and entrypoint metadata, while `create_applet()` in `applet.py` provides the host-loadable widget factory. `standalone.py` launches the same applet as an independent window.

## Configuration

UI preferences are stored through Qt `QSettings` under the `brunonlinespace` organisation and the applet’s application name. Power and Thermal Inspector saves the active view, per-view filters, column widths and sorting, and Metadata Details visibility and layout.

The applet does not use configuration persistence as a path to modify the inspected Linux subsystem.

## Scope

Power and Thermal Inspector owns point-in-time power/thermal state. Continuous performance monitoring, policy control and hardware tuning remain outside its scope.

## License

GNU General Public License v3.0 or later. See [`LICENSE`](LICENSE).

## Links

- LinSpectacles organisation: <https://github.com/linspectacles/>
- LinSpectacles Hub: <https://github.com/linspectacles/linspectacles-hub>
- LinSpectacles Fedora COPR: <https://copr.fedorainfracloud.org/coprs/brunonlinespace/linspectacles/>
- Repository: <https://github.com/linspectacles/power-thermal-inspector>
- Issues: <https://github.com/linspectacles/power-thermal-inspector/issues>

<p align="center">
  <a href="https://github.com/linspectacles/power-thermal-inspector">
    <img
      src="power_thermal_inspector/icon.png"
      alt="Power and Thermal Inspector"
      width="256"
    >
  </a>
</p>
