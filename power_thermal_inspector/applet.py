#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# LinSpectacles - Linux Inspection Suite
# Copyright (C) 2026 brunonlinespace
# GPL-3.0-or-later

APPLET_ID = "linspectacles-power-thermal-inspector"
APPLET_NAME = "Power and Thermal Inspector"
APPLET_VERSION = "0.0.7"
APPLET_AUTHOR = "brunonlinespace"
APPLET_EDITOR = "brunonlinespace"
APPLET_PUBLISHER = "brunonlinespace"
APPLET_ORGANIZATION_ID = "linspectacles"
APPLET_ORGANIZATION_URL = "https://github.com/linspectacles/"
APPLET_REPOSITORY = "https://github.com/linspectacles/power-thermal-inspector"

from pathlib import Path
from datetime import datetime
import json
import time

from PyQt6.QtCore import QSettings, Qt, QUrl
from PyQt6.QtGui import QColor, QKeySequence, QPixmap, QShortcut, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ._support import BaseInspectorTab, export_records_dialog, metadata_font_qss
from .power_thermal_data import (
    discover_thermal_zones,
    discover_cooling_devices,
    discover_cpufreq_policies,
    discover_power_supplies,
    discover_powercap_domains,
    thermal_zone_details,
    cooling_device_details,
    cpufreq_details,
    power_supply_details,
    powercap_details,
    format_khz,
    format_micro,
    format_temp_millic,
    state_text,
)


_VIEW_ORDER = ("thermal", "cooling", "cpufreq", "supplies", "powercaps")
_VIEW_SPECS = {
    "thermal": {
        "label": "Thermal Zones",
        "counter": "Total Thermal Zones",
        "filter_label": "Status:",
        "filters": ["All", "Enabled", "Disabled", "Unknown"],
        "columns": [
            ("name", "Zone", 130, "left"),
            ("type", "Type", 190, "left"),
            ("temperature", "Temperature", 120, "right"),
            ("mode", "Mode", 100, "left"),
            ("trip_count", "Trips", 75, "right"),
            ("cooling_count", "Cooling Devices", 125, "right"),
        ],
        "numeric": {"trip_count", "cooling_count"},
    },
    "cooling": {
        "label": "Cooling Devices",
        "counter": "Total Cooling Devices",
        "filter_label": "Status:",
        "filters": ["All", "Active", "Inactive", "At Maximum", "Unknown"],
        "columns": [
            ("name", "Cooling Device", 150, "left"),
            ("type", "Type", 190, "left"),
            ("cur_state", "Current State", 115, "right"),
            ("max_state", "Maximum State", 120, "right"),
            ("zones_text", "Thermal Zones", 240, "left"),
        ],
        "numeric": set(),
    },
    "cpufreq": {
        "label": "CPU Frequency",
        "counter": "Total CPU Frequency Policies",
        "filter_label": "Governor:",
        "filters": ["All"],
        "columns": [
            ("name", "Policy", 110, "left"),
            ("cpus", "CPUs", 150, "left"),
            ("driver", "Driver", 180, "left"),
            ("governor", "Governor", 140, "left"),
            ("current", "Current", 110, "right"),
            ("policy_range", "Policy Range", 180, "left"),
            ("hardware_range", "Hardware Range", 180, "left"),
        ],
        "numeric": set(),
    },
    "supplies": {
        "label": "Power Supplies",
        "counter": "Total Power Supplies",
        "filter_label": "Type:",
        "filters": ["All"],
        "columns": [
            ("name", "Supply", 110, "left"),
            ("type", "Type", 110, "left"),
            ("status", "Status", 120, "left"),
            ("capacity", "Capacity", 90, "right"),
            ("health", "Health", 110, "left"),
            ("online", "Online", 80, "left"),
        ],
        "numeric": set(),
    },
    "powercaps": {
        "label": "Power Caps",
        "counter": "Total Power Cap Domains",
        "filter_label": "Status:",
        "filters": ["All", "Enabled", "Disabled", "Unknown"],
        "columns": [
            ("name", "Domain", 220, "left"),
            ("enabled", "Enabled", 85, "left"),
            ("energy", "Energy Counter", 135, "right"),
            ("max_energy", "Max Energy Range", 145, "right"),
            ("constraint_count", "Constraints", 95, "right"),
        ],
        "numeric": {"constraint_count"},
    },
}


def _detail_canvas(owner):
    widget = QTextEdit()
    widget.setReadOnly(True)
    widget.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
    font = getattr(owner, "_metadata_font", None)
    font_rule = metadata_font_qss(font) if font is not None else ""
    if font is not None:
        widget.setFont(font)
        widget.document().setDefaultFont(font)
        widget.setCurrentFont(font)
    widget.setStyleSheet(
        "QTextEdit { "
        f"{font_rule} "
        "background-color: #151719; color: #dcdcdc; border: 1px solid #333333; "
        "}"
    )
    return widget


def _formats():
    key = QTextCharFormat()
    key.setForeground(QColor("#9cdcfe"))
    key.setFontWeight(600)
    value = QTextCharFormat()
    value.setForeground(QColor("#dcdcdc"))
    return key, value


def _append_heading(widget, text):
    key, value = _formats()
    cursor = widget.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    if cursor.position() > 0:
        cursor.insertText("\n", value)
    cursor.insertText(str(text) + "\n", key)
    widget.setTextCursor(cursor)


def _append_property(widget, key_text, value_text):
    key, value = _formats()
    cursor = widget.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    cursor.insertText(f"{key_text}: ", key)
    cursor.insertText(str(value_text if value_text not in (None, "") else "Not reported") + "\n", value)
    widget.setTextCursor(cursor)


def _populate_sources(widget):
    widget.clear()
    groups = [
        ("Thermal", [
            "/sys/class/thermal/thermal_zone*",
            "/sys/class/thermal/cooling_device*",
            "Thermal zones, temperatures, trip points, policies, cooling-device state and relationships where exposed.",
        ]),
        ("CPU Frequency", [
            "/sys/devices/system/cpu/cpufreq/policy*",
            "Kernel CPU-frequency policy, driver, governor, range and current-frequency interfaces.",
        ]),
        ("Power Supplies", [
            "/sys/class/power_supply/*",
            "Battery, AC, USB and other power-supply state and electrical attributes exposed by the kernel.",
        ]),
        ("Power Caps", [
            "/sys/class/powercap/*",
            "Kernel power-cap domains, cumulative energy counters and exposed constraints.",
        ]),
        ("Optional Context", [
            "/sys/class/hwmon/*",
            "/sys/firmware/acpi/platform_profile",
            "/sys/firmware/acpi/platform_profile_choices",
            "Optional hardware-monitor and ACPI platform-profile context is used only when the running system exposes it.",
        ]),
        ("Boundaries", [
            "Power and Thermal Inspector is point-in-time and read-only. Values remain unchanged until Refresh.",
            "No governor, frequency limit, trip point, cooling state, fan, battery threshold, platform profile, power-cap constraint or other sysfs setting is written.",
            "The Monitor from the earlier combined experiment is intentionally not part of this applet.",
        ]),
    ]
    for heading, lines in groups:
        _append_heading(widget, heading)
        for line in lines:
            _append_property(widget, "Source" if line.startswith("/") else "Note", line)
    cursor = widget.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.Start)
    widget.setTextCursor(cursor)
    widget.verticalScrollBar().setValue(0)


class PowerThermalOptionsDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle("Options — Power and Thermal Inspector")
        self.resize(940, 690)

        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        appearance = QWidget()
        layout = QVBoxLayout(appearance)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        heading = QLabel("Record details")
        font = heading.font(); font.setBold(True); heading.setFont(font)
        layout.addWidget(heading)
        note = QLabel("Choose how the power and thermal inventory and Metadata Details are arranged.")
        note.setWordWrap(True); layout.addWidget(note)
        row = QHBoxLayout(); row.addWidget(QLabel("Record details layout:"))
        self.orientation = QComboBox(); self.orientation.addItems(["Horizontal", "Vertical"])
        self.orientation.setCurrentText(owner.details_orientation.title())
        self.orientation.currentTextChanged.connect(lambda text: owner.set_details_orientation(str(text).lower(), persist=True))
        row.addWidget(self.orientation); row.addStretch(1); layout.addLayout(row)
        self.show_metadata = QCheckBox("Show Metadata Details panel (F3)")
        self.show_metadata.setChecked(owner.metadata_panel_visible)
        self.show_metadata.toggled.connect(lambda checked: owner.set_metadata_panel_visible(bool(checked), persist=True))
        layout.addWidget(self.show_metadata)
        shortcuts = QLabel(
            "Shortcuts: F3 hides/restores Metadata Details; Shift+F5 refreshes the active inventory; "
            "Ctrl+L toggles Horizontal/Vertical; Ctrl+/ opens Options."
        )
        shortcuts.setWordWrap(True); layout.addWidget(shortcuts); layout.addStretch(1)
        tabs.addTab(appearance, "Appearance")

        sources = QWidget(); sources_layout = QVBoxLayout(sources)
        sources_layout.setContentsMargins(12, 12, 12, 12); sources_layout.setSpacing(10)
        sources_heading = QLabel("Data Sources")
        sources_font = sources_heading.font(); sources_font.setBold(True); sources_font.setPointSize(max(11, sources_font.pointSize())); sources_heading.setFont(sources_font)
        sources_layout.addWidget(sources_heading)
        sources_note = QLabel("Direct Linux kernel/sysfs interfaces used by this read-only power and thermal inspector. Optional attributes are displayed only when exposed.")
        sources_note.setWordWrap(True); sources_layout.addWidget(sources_note)
        self.sources_text = _detail_canvas(owner); _populate_sources(self.sources_text)
        sources_layout.addWidget(self.sources_text, 1)
        tabs.addTab(sources, "Sources")

        export = QWidget(); export_layout = QVBoxLayout(export)
        export_layout.setContentsMargins(12, 12, 12, 12); export_layout.setSpacing(10)
        export_heading = QLabel("Export")
        export_font = export_heading.font(); export_font.setBold(True); export_heading.setFont(export_font)
        export_layout.addWidget(export_heading)
        export_note = QLabel("Export uses data already collected in this session; unopened views are not scanned in the background.")
        export_note.setWordWrap(True); export_layout.addWidget(export_note)
        self.export_checks = {}
        for key in _VIEW_ORDER:
            checkbox = QCheckBox(_VIEW_SPECS[key]["label"]); checkbox.setChecked(True)
            self.export_checks[key] = checkbox; export_layout.addWidget(checkbox)
        self.export_metadata = QCheckBox("Metadata Details"); export_layout.addWidget(self.export_metadata)
        export_layout.addStretch(1)
        export_row = QHBoxLayout(); export_row.addStretch(1)
        export_button = QPushButton("Export Selected Views...")
        export_button.clicked.connect(self._export); export_row.addWidget(export_button); export_layout.addLayout(export_row)
        tabs.addTab(export, "Export")

        # About follows the Interrupts Inspector implementation authority.
        about = QWidget()
        about_layout = QVBoxLayout(about)
        about_layout.setContentsMargins(24, 20, 24, 18)
        about_layout.setSpacing(8)

        icon_label = QLabel()
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_label.setFixedSize(112, 112)
        icon_path = Path(__file__).resolve().parent / "icon.png"
        if icon_path.is_file():
            pix = QPixmap(str(icon_path))
            if not pix.isNull():
                icon_label.setPixmap(
                    pix.scaled(
                        112,
                        112,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        about_layout.addWidget(icon_label, alignment=Qt.AlignmentFlag.AlignHCenter)

        name = QLabel("<h2 style='margin:0'>Power and Thermal Inspector</h2>")
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        about_layout.addWidget(name)

        version = QLabel(f"Version {APPLET_VERSION}")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        about_layout.addWidget(version)

        slogan = QLabel("<b>Expose. Explore. Explain.</b>")
        slogan.setAlignment(Qt.AlignmentFlag.AlignCenter)
        about_layout.addWidget(slogan)

        desc = QLabel(
            "A read-only LinSpectacles applet for inspecting Linux thermal zones, cooling devices, "
            "CPU frequency policies, power supplies and kernel power-cap domains."
        )
        desc.setWordWrap(True)
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        about_layout.addWidget(desc)

        details = QLabel(
            "<b>Build:</b> Standalone LinSpectacles applet<br>"
            "<b>Organisation ID:</b> "
            f"<a href='{APPLET_ORGANIZATION_URL}'>{APPLET_ORGANIZATION_ID}</a><br>"
            f"<b>Applet ID:</b> {APPLET_ID}"
        )
        details.setWordWrap(True)
        details.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextBrowserInteraction
            | Qt.TextInteractionFlag.TextSelectableByMouse
        )
        details.setOpenExternalLinks(True)
        details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        about_layout.addWidget(details)

        copyright_label = QLabel(
            "Copyright © 2026 "
            "<a href='https://github.com/brunonlinespace'>brunonlinespace</a>"
        )
        copyright_label.setOpenExternalLinks(True)
        copyright_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        about_layout.addWidget(copyright_label)

        license_label = QLabel("Licensed under GNU GPLv3 or later.")
        license_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        about_layout.addWidget(license_label)

        source_root = Path(__file__).resolve().parent.parent
        readme_url = QUrl.fromLocalFile(str(source_root / "README.md")).toString()
        license_url = QUrl.fromLocalFile(str(source_root / "LICENSE")).toString()
        links = QLabel(
            f"<a href='{readme_url}'>README</a> "
            "&nbsp;·&nbsp; "
            f"<a href='{license_url}'>License</a> "
            "&nbsp;·&nbsp; "
            f"<a href='{APPLET_REPOSITORY}'>Repository</a>"
        )
        links.setOpenExternalLinks(True)
        links.setAlignment(Qt.AlignmentFlag.AlignCenter)
        about_layout.addWidget(links)
        about_layout.addStretch(1)
        tabs.addTab(about, "About")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject); root.addWidget(buttons)

    def _export(self):
        selected = [key for key, checkbox in self.export_checks.items() if checkbox.isChecked()]
        self.owner.export_selected_views(selected, include_metadata=self.export_metadata.isChecked(), parent=self)


class PowerThermalTab(BaseInspectorTab):
    NUMERIC_COLUMNS = {"trip_count", "cooling_count"}
    BYTE_COLUMNS = set()

    def __init__(self, parent=None):
        spec = _VIEW_SPECS["thermal"]
        super().__init__(spec["counter"], spec["columns"], spec["filters"], parent)
        self.export_title = APPLET_NAME
        self._settings = QSettings("brunonlinespace", "Power and Thermal Inspector")
        self._datasets = {key: [] for key in _VIEW_ORDER}
        self._snapshots = {key: None for key in _VIEW_ORDER}
        self._loaded_views = set()
        self._current_view = "thermal"
        self._filters = {key: "All" for key in _VIEW_ORDER}
        self._column_widths = {key: None for key in _VIEW_ORDER}
        self._sort_state = {key: {"column": "", "descending": False} for key in _VIEW_ORDER}
        self._restoring_view_state = False
        self._host_column_callback = None
        self._host_hidden_all = set()
        self._details_cache = {key: {} for key in _VIEW_ORDER}

        # Exact Interrupts Inspector shell pattern: applet-specific selector before Refresh / Options.
        self.view_label = QLabel("View:")
        self.view_label.setStyleSheet("font-weight: 600;")
        self.view_combo = QComboBox(); self.view_combo.addItems([_VIEW_SPECS[key]["label"] for key in _VIEW_ORDER]); self.view_combo.setMinimumWidth(170)
        refresh_index = self.dash_layout.indexOf(self.refresh_btn)
        self.dash_layout.insertWidget(refresh_index, self.view_label)
        self.dash_layout.insertWidget(refresh_index + 1, self.view_combo)
        self.view_combo.currentTextChanged.connect(self._view_changed)

        self.refresh_btn.setText("Refresh")
        self.export_btn.setText("Options...")
        try:
            self.export_btn.clicked.disconnect()
        except TypeError:
            pass
        self.export_btn.clicked.connect(self.show_options)
        self.export_btn.setEnabled(True)

        self.details_orientation = "horizontal"
        self.metadata_panel_visible = True
        self._load_ui_state()
        self._install_shortcuts()
        self.category_dropdown.currentTextChanged.connect(self._filter_changed)
        self.table.horizontalHeader().sectionResized.connect(self._column_resized)

        self.view_combo.blockSignals(True)
        self.view_combo.setCurrentText(_VIEW_SPECS[self._current_view]["label"])
        self.view_combo.blockSignals(False)
        self._configure_view(self._current_view, refresh=False)
        self.load_modules()

    def apply_host_settings(self, settings=None, column_visibility_callback=None):
        settings = settings or {}
        super().apply_host_settings({"metadata_font": settings.get("metadata_font", ""), "hidden_columns": []}, None)
        self._host_column_callback = column_visibility_callback if callable(column_visibility_callback) else None
        self._host_hidden_all = {str(item) for item in settings.get("hidden_columns", [])}
        self.column_visibility.set_changed_callback(self._column_visibility_changed)
        self._apply_view_hidden_columns()

    def _view_prefix(self, view=None):
        return str(view or self._current_view)

    def _visibility_columns(self):
        prefix = self._view_prefix()
        return [(f"{prefix}:{cid}", label, width, align) for cid, label, width, align in self.columns]

    def _apply_view_hidden_columns(self):
        if not hasattr(self, "column_visibility"):
            return
        self.column_visibility.columns = self._visibility_columns()
        prefix = self._view_prefix() + ":"
        current = [item for item in self._host_hidden_all if item.startswith(prefix)]
        self.column_visibility.apply_hidden(current)

    def _column_visibility_changed(self, hidden_current):
        prefix = self._view_prefix() + ":"
        self._host_hidden_all = {item for item in self._host_hidden_all if not item.startswith(prefix)}
        self._host_hidden_all.update(str(item) for item in hidden_current)
        if callable(self._host_column_callback):
            self._host_column_callback(sorted(self._host_hidden_all))

    def _install_shortcuts(self):
        self._metadata_shortcut = QShortcut(QKeySequence("F3"), self)
        self._metadata_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._metadata_shortcut.activated.connect(self.toggle_metadata_panel)
        self._layout_shortcut = QShortcut(QKeySequence("Ctrl+L"), self)
        self._layout_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._layout_shortcut.activated.connect(self.toggle_details_orientation)
        self._refresh_shortcut = QShortcut(QKeySequence("Shift+F5"), self)
        self._refresh_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._refresh_shortcut.activated.connect(self.load_modules)
        self._options_shortcut = QShortcut(QKeySequence("Ctrl+/"), self)
        self._options_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._options_shortcut.activated.connect(self.show_options)

    def _load_ui_state(self):
        orientation = str(self._settings.value("details_orientation", "horizontal") or "horizontal").lower()
        self.set_details_orientation(orientation if orientation in {"horizontal", "vertical"} else "horizontal", persist=False)
        visible = self._settings.value("metadata_panel_visible", True)
        if isinstance(visible, str):
            visible = visible.strip().lower() not in {"0", "false", "no", "off"}
        self.set_metadata_panel_visible(bool(visible), persist=False)

        active_view = str(self._settings.value("active_view", "thermal") or "thermal").lower()
        self._current_view = active_view if active_view in _VIEW_SPECS else "thermal"

        for key in _VIEW_ORDER:
            self._filters[key] = str(self._settings.value(f"views/{key}/filter", "All") or "All")
            raw_widths = self._settings.value(f"views/{key}/column_widths", "")
            widths = None
            if raw_widths not in (None, ""):
                try:
                    candidate = json.loads(str(raw_widths))
                    if isinstance(candidate, list) and len(candidate) == len(_VIEW_SPECS[key]["columns"]):
                        widths = [max(24, int(value)) for value in candidate]
                except (TypeError, ValueError, json.JSONDecodeError):
                    widths = None
            self._column_widths[key] = widths

            column = str(self._settings.value(f"views/{key}/sort_column", "") or "")
            valid_columns = {item[0] for item in _VIEW_SPECS[key]["columns"]}
            if column not in valid_columns:
                column = ""
            descending = self._settings.value(f"views/{key}/sort_descending", False)
            if isinstance(descending, str):
                descending = descending.strip().lower() in {"1", "true", "yes", "on"}
            self._sort_state[key] = {"column": column, "descending": bool(descending)}

    def _persist_view_state(self, key=None):
        key = str(key or self._current_view)
        if key not in _VIEW_SPECS:
            return
        self._settings.setValue("active_view", self._current_view)
        self._settings.setValue(f"views/{key}/filter", self._filters.get(key, "All"))
        widths = self._column_widths.get(key)
        if widths:
            self._settings.setValue(f"views/{key}/column_widths", json.dumps(widths))
        state = self._sort_state.get(key, {})
        self._settings.setValue(f"views/{key}/sort_column", state.get("column", ""))
        self._settings.setValue(f"views/{key}/sort_descending", bool(state.get("descending", False)))
        self._settings.sync()

    def _capture_column_widths(self, key=None):
        key = str(key or self._current_view)
        if key not in _VIEW_SPECS or self.table.columnCount() != len(_VIEW_SPECS[key]["columns"]):
            return
        self._column_widths[key] = [self.table.columnWidth(index) for index in range(self.table.columnCount())]

    def _column_resized(self, logical_index, old_size, new_size):
        if self._restoring_view_state or logical_index < 0:
            return
        self._capture_column_widths(self._current_view)
        self._persist_view_state(self._current_view)

    def _filter_changed(self, text):
        self._filters[self._current_view] = str(text or "All")
        if not self._restoring_view_state:
            self._persist_view_state(self._current_view)

    def _apply_persisted_sort(self, view, records):
        state = self._sort_state.get(view, {})
        column = state.get("column", "")
        if not column:
            return list(records)
        valid_columns = {item[0] for item in _VIEW_SPECS[view]["columns"]}
        if column not in valid_columns:
            return list(records)
        numeric = column in _VIEW_SPECS[view]["numeric"]
        def key_func(record):
            value = record.get(column, "")
            if numeric:
                try:
                    return int(value or 0)
                except (TypeError, ValueError):
                    return 0
            return str(value).lower()
        return sorted(records, key=key_func, reverse=bool(state.get("descending", False)))

    def _update_sort_indicator(self, view=None):
        view = str(view or self._current_view)
        state = self._sort_state.get(view, {})
        column = state.get("column", "")
        header = self.table.horizontalHeader()
        valid = [item[0] for item in self.columns]
        if column in valid:
            header.setSortIndicatorShown(True)
            header.setSortIndicator(valid.index(column), Qt.SortOrder.DescendingOrder if state.get("descending", False) else Qt.SortOrder.AscendingOrder)
        else:
            header.setSortIndicatorShown(False)

    def sort_by_section(self, section):
        if not (0 <= section < len(self.columns)):
            return
        column = self.columns[section][0]
        state = self._sort_state.setdefault(self._current_view, {"column": "", "descending": False})
        if state.get("column") == column:
            state["descending"] = not bool(state.get("descending", False))
        else:
            state["column"] = column
            state["descending"] = False
        self._datasets[self._current_view] = self._apply_persisted_sort(self._current_view, self._datasets[self._current_view])
        self.modules_data = list(self._datasets[self._current_view])
        self._persist_view_state(self._current_view)
        self._update_sort_indicator(self._current_view)
        self.filter_modules()

    def set_metadata_panel_visible(self, visible, *, persist=True):
        self.metadata_panel_visible = bool(visible)
        if self.splitter.count() > 1:
            panel = self.splitter.widget(1)
            if panel is not None:
                panel.setVisible(self.metadata_panel_visible)
        if persist:
            self._settings.setValue("metadata_panel_visible", self.metadata_panel_visible); self._settings.sync()

    def toggle_metadata_panel(self):
        self.set_metadata_panel_visible(not self.metadata_panel_visible, persist=True)

    def set_details_orientation(self, orientation, *, persist=True):
        orientation = str(orientation or "horizontal").lower()
        if orientation not in {"horizontal", "vertical"}:
            orientation = "horizontal"
        self.details_orientation = orientation
        if orientation == "vertical":
            self.splitter.setOrientation(Qt.Orientation.Vertical)
            panel = self.splitter.widget(1); panel_layout = panel.layout() if panel is not None else None
            if panel_layout is not None: panel_layout.setContentsMargins(0, 8, 0, 0)
            self.splitter.setSizes([430, 300])
        else:
            self.splitter.setOrientation(Qt.Orientation.Horizontal)
            panel = self.splitter.widget(1); panel_layout = panel.layout() if panel is not None else None
            if panel_layout is not None: panel_layout.setContentsMargins(8, 0, 0, 0)
            self.splitter.setSizes([480, 700])
        if persist:
            self._settings.setValue("details_orientation", orientation); self._settings.sync()

    def toggle_details_orientation(self):
        self.set_details_orientation("vertical" if self.details_orientation == "horizontal" else "horizontal", persist=True)

    def _view_key_from_label(self, label):
        for key in _VIEW_ORDER:
            if _VIEW_SPECS[key]["label"] == label:
                return key
        return "thermal"

    def _view_changed(self, label):
        previous = self._current_view
        self._capture_column_widths(previous)
        self._persist_view_state(previous)
        key = self._view_key_from_label(label)
        self._configure_view(key, refresh=False)
        self._settings.setValue("active_view", key)
        self._settings.sync()
        if key not in self._loaded_views:
            self.load_modules()
        else:
            self.modules_data = list(self._datasets[key])
            self.filter_modules()
            self.set_status(f"Showing collected {_VIEW_SPECS[key]['label']} data.")

    def _dynamic_filters(self, key):
        if key == "cpufreq":
            values = sorted({str(r.get("governor")) for r in self._datasets[key] if str(r.get("governor", "")) not in {"", "Not exposed"}})
            return ["All"] + values
        if key == "supplies":
            values = sorted({str(r.get("type")) for r in self._datasets[key] if str(r.get("type", "")) not in {"", "Not exposed"}})
            return ["All"] + values
        return list(_VIEW_SPECS[key]["filters"])

    def _configure_view(self, key, *, refresh=False):
        if key not in _VIEW_SPECS:
            key = "thermal"
        self._current_view = key
        spec = _VIEW_SPECS[key]
        self.total_label_text = spec["counter"]
        self.columns = list(spec["columns"])
        self.NUMERIC_COLUMNS = set(spec["numeric"])
        self.stats_label.setText(f"{self.total_label_text}: {len(self._datasets.get(key, []))}")
        self._restoring_view_state = True
        try:
            self.table.setSortingEnabled(False); self.table.clearContents(); self.table.setRowCount(0)
            self.table.setColumnCount(len(self.columns)); self.table.setHorizontalHeaderLabels([col[1] for col in self.columns])
            widths = self._column_widths.get(key)
            for index, (_cid, _label, width, _align) in enumerate(self.columns):
                self.table.setColumnWidth(index, widths[index] if widths and index < len(widths) else width)
            self._apply_view_hidden_columns()
            self.category_label.setText(spec["filter_label"])
            self.category_dropdown.blockSignals(True)
            self.category_dropdown.clear(); self.category_dropdown.addItems(self._dynamic_filters(key))
            saved = self._filters.get(key, "All")
            available = [self.category_dropdown.itemText(i) for i in range(self.category_dropdown.count())]
            if saved not in available:
                saved = "All"
            self.category_dropdown.setCurrentText(saved)
            self.category_dropdown.blockSignals(False)
            self._update_sort_indicator(key)
        finally:
            self._restoring_view_state = False
        self.search_entry.setPlaceholderText(f"Search {spec['label'].lower()}...")
        self.clear_info()
        if refresh:
            self.load_modules()

    def _decorate_records(self, key, records):
        for record in records:
            if key == "cooling":
                record["zones_text"] = ", ".join(record.get("zones") or []) or "—"
            elif key == "cpufreq":
                pmin, pmax = record.get("policy_min_raw"), record.get("policy_max_raw")
                hmin, hmax = record.get("hardware_min_raw"), record.get("hardware_max_raw")
                record["policy_range"] = f"{format_khz(pmin)} – {format_khz(pmax)}" if pmin is not None and pmax is not None else "Not exposed"
                record["hardware_range"] = f"{format_khz(hmin)} – {format_khz(hmax)}" if hmin is not None and hmax is not None else "Not exposed"
        return records

    def _collect(self, key):
        return {
            "thermal": discover_thermal_zones,
            "cooling": discover_cooling_devices,
            "cpufreq": discover_cpufreq_policies,
            "supplies": discover_power_supplies,
            "powercaps": discover_powercap_domains,
        }[key]()

    def load_modules(self):
        key = self._current_view
        try:
            records = self._decorate_records(key, list(self._collect(key)))
        except Exception as exc:
            self.set_status(f"Failed to read {_VIEW_SPECS[key]['label']}: {exc}")
            return
        acquired_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self._snapshots[key] = {"available": True, "records": records, "acquired_at": acquired_at}
        self._details_cache[key] = {}
        records = self._apply_persisted_sort(key, records)
        self._datasets[key] = records; self._loaded_views.add(key); self.modules_data = list(records)
        self._restoring_view_state = True
        self.category_dropdown.blockSignals(True)
        try:
            current_filter = self._filters.get(key, "All")
            values = self._dynamic_filters(key)
            self.category_dropdown.clear(); self.category_dropdown.addItems(values)
            selected_filter = current_filter if current_filter in values else "All"
            self.category_dropdown.setCurrentText(selected_filter)
            self._filters[key] = selected_filter
        finally:
            self.category_dropdown.blockSignals(False)
            self._restoring_view_state = False
        self._update_sort_indicator(key)
        self.stats_label.setText(f"{self.total_label_text}: {len(records)}")
        self.filter_modules()
        if records:
            self.set_status(f"Refreshed {_VIEW_SPECS[key]['label']}: {len(records)} record(s).")
        else:
            self.set_status(self._empty_message(key))

    def _empty_message(self, key):
        return {
            "thermal": "No thermal zones are exposed by the current environment.",
            "cooling": "No cooling devices are exposed by the current environment.",
            "cpufreq": "No CPU frequency policy interface is exposed by the current environment.",
            "supplies": "No power supplies are exposed by the current environment.",
            "powercaps": "No power-cap domain interface is exposed by the current environment.",
        }[key]

    def _matches_filter(self, key, record, selected):
        if selected == "All":
            return True
        if key == "thermal":
            mode = str(record.get("mode", "")).lower()
            if selected == "Enabled": return mode == "enabled"
            if selected == "Disabled": return mode == "disabled"
            return mode not in {"enabled", "disabled"}
        if key == "cooling":
            cur, maximum = record.get("cur_state_raw"), record.get("max_state_raw")
            if selected == "Active": return cur is not None and cur > 0
            if selected == "Inactive": return cur == 0
            if selected == "At Maximum": return cur is not None and maximum is not None and cur == maximum
            return cur is None
        if key == "cpufreq":
            return str(record.get("governor", "")) == selected
        if key == "supplies":
            return str(record.get("type", "")) == selected
        if key == "powercaps":
            enabled = record.get("enabled_raw")
            if selected == "Enabled": return enabled == 1
            if selected == "Disabled": return enabled == 0
            return enabled is None
        return True

    def filter_modules(self, *_):
        query = self.search_entry.text().strip().lower()
        selected = self.category_dropdown.currentText()
        key = self._current_view
        matches = []
        for record in self.modules_data:
            if not self._matches_filter(key, record, selected):
                continue
            if query and not any(
                query in str(value).lower()
                for field, value in record.items()
                if not str(field).startswith("_") and not isinstance(value, (dict, list, tuple, set))
            ):
                continue
            matches.append(record)

        blocked = self.table.blockSignals(True)
        try:
            self.clear_info(); self.table.clearSelection(); self.table.setSortingEnabled(False); self.table.setRowCount(len(matches))
            from PyQt6.QtWidgets import QTableWidgetItem
            for row, record in enumerate(matches):
                for col_index, (cid, _label, _width, alignment) in enumerate(self.columns):
                    item = QTableWidgetItem(str(record.get(cid, "")))
                    if col_index == 0:
                        item.setData(Qt.ItemDataRole.UserRole, record)
                    if alignment == "right":
                        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    else:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                    self.table.setItem(row, col_index, item)
        finally:
            self.table.blockSignals(blocked)

        self.clear_info()
        if matches:
            blocked = self.table.blockSignals(True)
            try:
                self.table.setCurrentCell(0, 0); self.table.selectRow(0)
            finally:
                self.table.blockSignals(blocked)
            self._render_record_details(matches[0], key)
        else:
            self.table.setCurrentCell(-1, -1)
        cursor = self.info_text.textCursor(); cursor.movePosition(QTextCursor.MoveOperation.Start); self.info_text.setTextCursor(cursor); self.info_text.verticalScrollBar().setValue(0)
        if query or selected != "All":
            self.filter_status_lbl.setText(f"(Showing {len(matches)} of {len(self.modules_data)} items)")
        else:
            self.filter_status_lbl.clear()

    def on_module_select(self):
        record = self.current_record()
        if record:
            self._render_record_details(record, self._current_view)
            cursor = self.info_text.textCursor(); cursor.movePosition(QTextCursor.MoveOperation.Start); self.info_text.setTextCursor(cursor); self.info_text.verticalScrollBar().setValue(0)

    def _details(self, key, record):
        cache_key = str(record.get("id") or record.get("path") or record.get("name"))
        cache = self._details_cache.setdefault(key, {})
        if cache_key not in cache:
            collector = {
                "thermal": thermal_zone_details,
                "cooling": cooling_device_details,
                "cpufreq": cpufreq_details,
                "supplies": power_supply_details,
                "powercaps": powercap_details,
            }[key]
            try:
                cache[cache_key] = collector(record)
            except Exception as exc:
                cache[cache_key] = {"record": record, "error": str(exc), "acquired_epoch": time.time()}
        return cache[cache_key]

    def _render_record_details(self, record, view):
        self.clear_info()
        details = self._details(view, record)
        if details.get("error"):
            self.append_info("--- Error ---\n")
            self.append_key_value("Read failed", details["error"])
            return
        if view == "thermal": self._render_thermal(record, details)
        elif view == "cooling": self._render_cooling(record, details)
        elif view == "cpufreq": self._render_cpufreq(record, details)
        elif view == "supplies": self._render_supply(record, details)
        else: self._render_powercap(record, details)
        self.append_info("\n--- Source ---\n")
        self.append_key_value("Object", record.get("name", "Not reported"))
        self.append_key_value("Sysfs Path", record.get("path", "Not reported"))
        self.append_key_value("Acquired", self._friendly_epoch(details.get("acquired_epoch")))
        self.append_info("Interpretation note: this is a point-in-time snapshot. Values remain unchanged until Refresh.\n")

    @staticmethod
    def _friendly_epoch(epoch):
        try:
            return datetime.fromtimestamp(float(epoch)).astimezone().isoformat(timespec="seconds")
        except Exception:
            return "Not reported"

    @staticmethod
    def _int_from_source(item):
        try:
            return int(item.get("value")) if item and item.get("state") == "ok" else None
        except Exception:
            return None

    def _render_thermal(self, record, details):
        files = details["files"]
        self.append_info("--- Thermal Zone ---\n")
        self.append_key_value("Zone", record.get("name"))
        self.append_key_value("Type", state_text(files["type"]))
        self.append_key_value("Mode", state_text(files["mode"]))
        self.append_key_value("Policy", state_text(files["policy"]))
        self.append_info("\n--- Temperature ---\n")
        value = self._int_from_source(files["temp"])
        self.append_key_value("Current Temperature", format_temp_millic(value))
        self.append_key_value("Raw Temperature", f"{value} millidegrees Celsius" if value is not None else state_text(files["temp"]))
        self.append_info("\n--- Trip Points ---\n")
        if not details["trips"]:
            self.append_key_value("Trip Points", "None exposed")
        for trip in details["trips"]:
            self.append_key_value(f"Trip {trip['index']}", f"{trip['type']} · {trip['temperature']} · hysteresis {trip['hysteresis']}")
        self.append_info("\n--- Cooling Relationships ---\n")
        if not details["cooling"]:
            self.append_key_value("Cooling Devices", "None exposed")
        for cooling in details["cooling"]:
            self.append_key_value(cooling["name"], f"{cooling['type']} · state {cooling['cur_state']} / {cooling['max_state']} · trip {cooling['trip_point']}")
        self.append_info("\n--- Thermal Policy ---\n")
        self.append_key_value("Sustainable Power", state_text(files["sustainable_power"]))
        self._render_extras(details.get("extras"))

    def _render_cooling(self, record, details):
        files = details["files"]
        self.append_info("--- Cooling Device ---\n")
        self.append_key_value("Device", record.get("name"))
        self.append_key_value("Type", state_text(files["type"]))
        self.append_info("\n--- State ---\n")
        self.append_key_value("Current State", state_text(files["cur_state"]))
        self.append_key_value("Maximum State", state_text(files["max_state"]))
        self.append_info("Interpretation note: cooling state numbers are driver-specific and are not converted to percentages.\n")
        self.append_info("\n--- Thermal Relationships ---\n")
        self.append_key_value("Thermal Zones", ", ".join(details.get("zones") or []) or "None identified")
        self._render_extras(details.get("extras"))

    def _render_cpufreq(self, record, details):
        files = details["files"]
        self.append_info("--- Policy ---\n")
        self.append_key_value("Policy", record.get("name"))
        self.append_key_value("Driver", state_text(files["scaling_driver"]))
        self.append_key_value("Governor", state_text(files["scaling_governor"]))
        self.append_info("\n--- CPUs ---\n")
        self.append_key_value("Affected CPUs", state_text(files["affected_cpus"]))
        self.append_key_value("Related CPUs", state_text(files["related_cpus"]))
        self.append_info("\n--- Frequency ---\n")
        for label, key in (("Current — scaling", "scaling_cur_freq"), ("Current — cpuinfo", "cpuinfo_cur_freq"), ("Policy Minimum", "scaling_min_freq"), ("Policy Maximum", "scaling_max_freq"), ("Hardware Minimum", "cpuinfo_min_freq"), ("Hardware Maximum", "cpuinfo_max_freq")):
            value = self._int_from_source(files[key])
            self.append_key_value(label, format_khz(value) if value is not None else state_text(files[key]))
        self.append_info("Interpretation note: current frequency is kernel/driver-reported; it is not claimed to be an instantaneous oscillator measurement.\n")
        self.append_info("\n--- Governor ---\n")
        self.append_key_value("Available Governors", state_text(files["scaling_available_governors"]))
        self.append_info("\n--- Energy / Performance Preference ---\n")
        self.append_key_value("Current Preference", state_text(files["energy_performance_preference"]))
        self.append_key_value("Available Preferences", state_text(files["energy_performance_available_preferences"]))
        context = details.get("global_context") or {}
        self.append_info("\n--- Driver Context ---\n")
        self.append_key_value("CPUFreq Boost", state_text(context.get("boost")))
        self.append_key_value("Platform Profile", state_text(context.get("platform_profile")))
        self.append_key_value("Available Platform Profiles", state_text(context.get("platform_profile_choices")))
        self._render_extras(details.get("extras"))

    def _render_supply(self, record, details):
        files = details["files"]
        self.append_info("--- Power Supply ---\n")
        for label, key in (("Supply", None), ("Type", "type"), ("Status", "status"), ("Health", "health"), ("Present", "present"), ("Online", "online"), ("Capacity Level", "capacity_level")):
            self.append_key_value(label, record.get("name") if key is None else state_text(files[key]))
        self.append_info("\n--- Capacity / Energy ---\n")
        units = {"energy_now": "uWh", "energy_full": "uWh", "energy_full_design": "uWh", "charge_now": "uAh", "charge_full": "uAh", "charge_full_design": "uAh"}
        for key, unit in units.items():
            value = self._int_from_source(files[key])
            self.append_key_value(key.replace("_", " ").title(), format_micro(value, unit) if value is not None else state_text(files[key]))
        self.append_key_value("Capacity", state_text(files["capacity"]))
        self.append_info("\n--- Electrical ---\n")
        for key, unit in (("power_now", "uW"), ("current_now", "uA"), ("voltage_now", "uV"), ("voltage_min_design", "uV"), ("voltage_max_design", "uV")):
            value = self._int_from_source(files[key])
            self.append_key_value(key.replace("_", " ").title(), format_micro(value, unit) if value is not None else state_text(files[key]))
        temp = self._int_from_source(files["temp"])
        self.append_key_value("Temperature", f"{temp / 10.0:.1f} °C" if temp is not None else state_text(files["temp"]))
        self.append_info("\n--- Battery Information ---\n")
        for key in ("technology", "cycle_count", "manufacturer", "model_name", "serial_number", "scope", "usb_type"):
            self.append_key_value(key.replace("_", " ").title(), state_text(files[key]))
        self.append_info("Interpretation note: energy (µWh) and charge (µAh) are preserved as different quantities; the Inspector does not silently convert between them.\n")
        self._render_extras(details.get("extras"))

    def _render_powercap(self, record, details):
        files = details["files"]
        self.append_info("--- Power Domain ---\n")
        self.append_key_value("Name", state_text(files["name"]))
        self.append_key_value("Enabled", state_text(files["enabled"]))
        self.append_key_value("Parent", record.get("parent_path") or "Root domain")
        self.append_info("\n--- Energy ---\n")
        for label, key, unit in (("Energy Counter", "energy_uj", "uJ"), ("Maximum Energy Counter Range", "max_energy_range_uj", "uJ"), ("Direct Power", "power_uw", "uW")):
            value = self._int_from_source(files[key])
            self.append_key_value(label, format_micro(value, unit) if value is not None else state_text(files[key]))
        self.append_info("Interpretation note: energy_uj is a cumulative counter. Inspector never derives watts from a single snapshot.\n")
        self.append_info("\n--- Constraints ---\n")
        if not details["constraints"]:
            self.append_key_value("Constraints", "None exposed")
        for constraint in details["constraints"]:
            name = state_text(constraint["name"])
            power = state_text(constraint["power_limit_uw"])
            window = state_text(constraint["time_window_us"])
            self.append_key_value(f"Constraint {constraint['index']}", f"{name} · power_limit_uw={power} · time_window_us={window}")
        self._render_extras(details.get("extras"))

    def _render_extras(self, extras):
        if not extras:
            return
        self.append_info("\n--- Additional Attributes ---\n")
        for row in extras[:60]:
            self.append_key_value(row.get("name"), row.get("value"))
        if len(extras) > 60:
            self.append_key_value("Additional Attributes", len(extras) - 60)
        self.append_info("Interpretation note: unknown/optional kernel attributes are preserved without assigning guessed semantics.\n")

    def show_options(self):
        PowerThermalOptionsDialog(self).exec()

    def metadata_details_for_export(self, view, record):
        original = self.info_text
        temporary = QTextEdit(); self.info_text = temporary
        try:
            self._render_record_details(record, view)
            return temporary.toPlainText()
        finally:
            self.info_text = original

    def export_selected_views(self, selected, *, include_metadata=False, parent=None):
        selected = list(selected or [])
        if not selected:
            QMessageBox.information(parent or self, "Export", "Select at least one Power and Thermal Inspector view to export.")
            return
        flat = []
        for key in _VIEW_ORDER:
            if key not in selected:
                continue
            spec = _VIEW_SPECS[key]
            records = self._datasets[key] if key in self._loaded_views else []
            if not records:
                flat.append({"view": spec["label"], "record": "", "field": "Status", "value": "No collected data."})
                continue
            for index, record in enumerate(records, 1):
                for cid, label, _width, _align in spec["columns"]:
                    flat.append({"view": spec["label"], "record": str(index), "field": label, "value": record.get(cid, "")})
                if include_metadata:
                    flat.append({"view": spec["label"], "record": str(index), "field": "Metadata Details", "value": self.metadata_details_for_export(key, record)})
        path = export_records_dialog(parent or self, APPLET_NAME, flat, columns=[("view", "View"), ("record", "Record"), ("field", "Field"), ("value", "Value")])
        if path is not None:
            self.set_status(f"Exported selected Power and Thermal Inspector views to {path}")


def create_applet(parent=None):
    return PowerThermalTab(parent=parent)


def run_standalone():
    import sys
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QApplication, QMainWindow
    from ._support import STANDALONE_STYLESHEET

    app = QApplication(sys.argv); app.setApplicationName(APPLET_NAME); app.setOrganizationName(APPLET_AUTHOR); app.setStyleSheet(STANDALONE_STYLESHEET)
    icon_path = Path(__file__).resolve().parent / "icon.png"
    if icon_path.is_file(): app.setWindowIcon(QIcon(str(icon_path)))
    window = QMainWindow(); window.setWindowTitle(f"{APPLET_NAME} {APPLET_VERSION} — LinSpectacles Applet")
    if icon_path.is_file(): window.setWindowIcon(QIcon(str(icon_path)))
    window.setCentralWidget(create_applet()); window.resize(1260, 760); window.show()
    return app.exec()
