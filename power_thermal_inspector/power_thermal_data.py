#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# LinSpectacles - Power and Thermal Inspector data layer
# GPL-3.0-or-later

from __future__ import annotations

import os
import re
import time
from pathlib import Path

THERMAL_ROOT = Path('/sys/class/thermal')
CPUFREQ_ROOT = Path('/sys/devices/system/cpu/cpufreq')
POWER_SUPPLY_ROOT = Path('/sys/class/power_supply')
POWERCAP_ROOT = Path('/sys/class/powercap')
HWMON_ROOT = Path('/sys/class/hwmon')
PLATFORM_PROFILE = Path('/sys/firmware/acpi/platform_profile')
PLATFORM_PROFILE_CHOICES = Path('/sys/firmware/acpi/platform_profile_choices')


def source_value(path: Path):
    path = Path(path)
    try:
        value = path.read_text(errors='replace').strip()
        return {'state': 'ok', 'value': value, 'path': str(path), 'error': ''}
    except FileNotFoundError:
        return {'state': 'not_exposed', 'value': '', 'path': str(path), 'error': ''}
    except PermissionError as exc:
        return {'state': 'permission_denied', 'value': '', 'path': str(path), 'error': str(exc)}
    except OSError as exc:
        return {'state': 'read_failed', 'value': '', 'path': str(path), 'error': str(exc)}


def state_text(item, *, empty='(empty)'):
    if not item:
        return 'Not exposed'
    state = item.get('state')
    if state == 'ok':
        return item.get('value') if item.get('value') != '' else empty
    if state == 'permission_denied':
        return 'Permission denied'
    if state == 'read_failed':
        return 'Read failed'
    if state == 'not_applicable':
        return 'Not applicable'
    return 'Not exposed'


def int_value(item):
    if not item or item.get('state') != 'ok':
        return None
    try:
        return int(str(item.get('value')).strip())
    except Exception:
        return None


def bool_value(item):
    value = int_value(item)
    if value is None:
        return None
    return bool(value)


def format_temp_millic(value):
    if value is None:
        return 'Not exposed'
    return f'{value / 1000.0:.1f} °C'


def format_khz(value):
    if value is None:
        return 'Not exposed'
    if abs(value) >= 1_000_000:
        return f'{value / 1_000_000.0:.2f} GHz'
    return f'{value / 1000.0:.0f} MHz'


def format_micro(value, unit):
    if value is None:
        return 'Not exposed'
    if unit == 'uW':
        return f'{value / 1_000_000.0:.3f} W'
    if unit == 'uV':
        return f'{value / 1_000_000.0:.3f} V'
    if unit == 'uA':
        return f'{value / 1_000_000.0:.3f} A'
    if unit == 'uWh':
        return f'{value / 1_000_000.0:.3f} Wh'
    if unit == 'uAh':
        return f'{value / 1_000_000.0:.3f} Ah'
    if unit == 'uJ':
        return f'{value / 1_000_000.0:.3f} J'
    if unit == 'us':
        return f'{value / 1_000_000.0:.6g} s'
    return f'{value} {unit}'


def natural_key(text):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r'(\d+)', str(text))]


def _glob_dirs(root: Path, pattern: str):
    try:
        return sorted([p for p in root.glob(pattern) if p.is_dir()], key=lambda p: natural_key(p.name))
    except OSError:
        return []


def _count_trip_points(path: Path):
    indexes = set()
    try:
        for p in path.glob('trip_point_*_temp'):
            m = re.match(r'trip_point_(\d+)_temp$', p.name)
            if m:
                indexes.add(int(m.group(1)))
    except OSError:
        pass
    return len(indexes)


def _cooling_links_for_zone(path: Path):
    rows = []
    try:
        for p in sorted(path.glob('cdev[0-9]*'), key=lambda x: natural_key(x.name)):
            if p.name.endswith('_trip_point'):
                continue
            try:
                target = p.resolve(strict=False)
            except OSError:
                target = p
            trip = source_value(path / f'{p.name}_trip_point')
            rows.append({'link': p.name, 'path': str(target), 'name': target.name, 'trip_point': state_text(trip)})
    except OSError:
        pass
    return rows


def discover_thermal_zones():
    rows = []
    for path in _glob_dirs(THERMAL_ROOT, 'thermal_zone*'):
        temp = source_value(path / 'temp')
        type_v = source_value(path / 'type')
        mode = source_value(path / 'mode')
        cooling = _cooling_links_for_zone(path)
        rows.append({
            'id': path.name,
            'name': path.name,
            'path': str(path),
            'type': state_text(type_v),
            'temperature_raw': int_value(temp),
            'temperature': format_temp_millic(int_value(temp)),
            'mode': state_text(mode),
            'trip_count': _count_trip_points(path),
            'cooling_count': len(cooling),
            'cooling_paths': [x['path'] for x in cooling],
            'acquired_epoch': time.time(),
        })
    return rows


def thermal_zone_details(record):
    path = Path(record['path'])
    files = {}
    for name in ('type', 'temp', 'mode', 'policy', 'sustainable_power'):
        files[name] = source_value(path / name)
    trips = []
    indexes = set()
    try:
        for p in path.glob('trip_point_*_temp'):
            m = re.match(r'trip_point_(\d+)_temp$', p.name)
            if m:
                indexes.add(int(m.group(1)))
    except OSError:
        pass
    for idx in sorted(indexes):
        t = source_value(path / f'trip_point_{idx}_temp')
        typ = source_value(path / f'trip_point_{idx}_type')
        hyst = source_value(path / f'trip_point_{idx}_hyst')
        trips.append({
            'index': idx,
            'type': state_text(typ),
            'temp_raw': int_value(t),
            'temperature': format_temp_millic(int_value(t)),
            'hyst_raw': int_value(hyst),
            'hysteresis': format_temp_millic(int_value(hyst)) if int_value(hyst) is not None else 'Not exposed',
        })
    cooling = []
    for link in _cooling_links_for_zone(path):
        cpath = Path(link['path'])
        cooling.append({
            **link,
            'type': state_text(source_value(cpath / 'type')),
            'cur_state': state_text(source_value(cpath / 'cur_state')),
            'max_state': state_text(source_value(cpath / 'max_state')),
        })
    extras = _additional_simple_files(path, known=set(files) | {f'trip_point_{i}_{suffix}' for i in indexes for suffix in ('temp','type','hyst')} | {x['link'] for x in cooling} | {x['link'] + '_trip_point' for x in cooling})
    return {'record': record, 'files': files, 'trips': trips, 'cooling': cooling, 'extras': extras, 'acquired_epoch': time.time()}


def discover_cooling_devices():
    rows = []
    zone_map = {}
    for zone in discover_thermal_zones():
        for cpath in zone.get('cooling_paths', []):
            zone_map.setdefault(os.path.realpath(cpath), []).append(zone['name'])
    for path in _glob_dirs(THERMAL_ROOT, 'cooling_device*'):
        cur = source_value(path / 'cur_state')
        mx = source_value(path / 'max_state')
        real = os.path.realpath(path)
        rows.append({
            'id': path.name,
            'name': path.name,
            'path': str(path),
            'type': state_text(source_value(path / 'type')),
            'cur_state_raw': int_value(cur),
            'cur_state': state_text(cur),
            'max_state_raw': int_value(mx),
            'max_state': state_text(mx),
            'zones': sorted(zone_map.get(real, []), key=natural_key),
            'acquired_epoch': time.time(),
        })
    return rows


def cooling_device_details(record):
    path = Path(record['path'])
    files = {name: source_value(path / name) for name in ('type','cur_state','max_state')}
    extras = _additional_simple_files(path, known=set(files))
    return {'record': record, 'files': files, 'zones': list(record.get('zones') or []), 'extras': extras, 'acquired_epoch': time.time()}


def discover_cpufreq_policies():
    rows = []
    for path in _glob_dirs(CPUFREQ_ROOT, 'policy*'):
        vals = {name: source_value(path / name) for name in (
            'affected_cpus','related_cpus','scaling_driver','scaling_governor','scaling_cur_freq',
            'cpuinfo_cur_freq','scaling_min_freq','scaling_max_freq','cpuinfo_min_freq','cpuinfo_max_freq',
            'energy_performance_preference')}
        current = int_value(vals['scaling_cur_freq'])
        if current is None:
            current = int_value(vals['cpuinfo_cur_freq'])
        rows.append({
            'id': path.name,
            'name': path.name,
            'path': str(path),
            'cpus': state_text(vals['affected_cpus']),
            'related_cpus': state_text(vals['related_cpus']),
            'driver': state_text(vals['scaling_driver']),
            'governor': state_text(vals['scaling_governor']),
            'current_raw': current,
            'current': format_khz(current),
            'policy_min_raw': int_value(vals['scaling_min_freq']),
            'policy_max_raw': int_value(vals['scaling_max_freq']),
            'hardware_min_raw': int_value(vals['cpuinfo_min_freq']),
            'hardware_max_raw': int_value(vals['cpuinfo_max_freq']),
            'epp': state_text(vals['energy_performance_preference']),
            'acquired_epoch': time.time(),
        })
    return rows


def cpufreq_details(record):
    path = Path(record['path'])
    known = {
        'affected_cpus','related_cpus','scaling_driver','scaling_governor','scaling_available_governors',
        'scaling_cur_freq','cpuinfo_cur_freq','scaling_min_freq','scaling_max_freq','cpuinfo_min_freq','cpuinfo_max_freq',
        'energy_performance_preference','energy_performance_available_preferences'
    }
    files = {name: source_value(path / name) for name in sorted(known)}
    extras = _additional_simple_files(path, known=known)
    global_context = {
        'boost': source_value(CPUFREQ_ROOT / 'boost'),
        'platform_profile': source_value(PLATFORM_PROFILE),
        'platform_profile_choices': source_value(PLATFORM_PROFILE_CHOICES),
    }
    for drv in ('intel_pstate','amd_pstate'):
        d = Path('/sys/devices/system/cpu') / drv
        if d.is_dir():
            global_context[drv] = _additional_simple_files(d, known=set(), max_files=30)
    return {'record': record, 'files': files, 'extras': extras, 'global_context': global_context, 'acquired_epoch': time.time()}


def discover_power_supplies():
    rows = []
    for path in _glob_dirs(POWER_SUPPLY_ROOT, '*'):
        vals = {name: source_value(path / name) for name in (
            'type','status','capacity','health','online','present','power_now','voltage_now','current_now','temp','model_name','manufacturer')}
        rows.append({
            'id': path.name,
            'name': path.name,
            'path': str(path),
            'type': state_text(vals['type']),
            'status': state_text(vals['status']),
            'capacity_raw': int_value(vals['capacity']),
            'capacity': f"{int_value(vals['capacity'])}%" if int_value(vals['capacity']) is not None else '—',
            'health': state_text(vals['health']),
            'online_raw': int_value(vals['online']),
            'online': ('Yes' if int_value(vals['online']) == 1 else 'No') if int_value(vals['online']) is not None else '—',
            'power_raw': int_value(vals['power_now']),
            'power': format_micro(int_value(vals['power_now']), 'uW') if int_value(vals['power_now']) is not None else '—',
            'voltage_raw': int_value(vals['voltage_now']),
            'voltage': format_micro(int_value(vals['voltage_now']), 'uV') if int_value(vals['voltage_now']) is not None else '—',
            'temp_raw': int_value(vals['temp']),
            'temperature': _format_supply_temp(int_value(vals['temp'])),
            'model': state_text(vals['model_name']),
            'manufacturer': state_text(vals['manufacturer']),
            'acquired_epoch': time.time(),
        })
    return rows


def _format_supply_temp(value):
    if value is None:
        return '—'
    # power_supply temp is conventionally tenths of a degree Celsius.
    return f'{value / 10.0:.1f} °C'


def power_supply_details(record):
    path = Path(record['path'])
    known = {
        'type','status','health','present','online','capacity','capacity_level',
        'energy_now','energy_full','energy_full_design','charge_now','charge_full','charge_full_design',
        'power_now','current_now','voltage_now','voltage_min_design','voltage_max_design','temp','cycle_count',
        'technology','manufacturer','model_name','serial_number','scope','usb_type'
    }
    files = {name: source_value(path / name) for name in sorted(known)}
    extras = _additional_simple_files(path, known=known)
    return {'record': record, 'files': files, 'extras': extras, 'acquired_epoch': time.time()}


def _walk_powercap_domains(root: Path):
    if not root.exists():
        return []
    out = []
    visited = set()

    def walk(path: Path, parent=None, depth=0):
        if depth > 12:
            return
        try:
            real = os.path.realpath(path)
        except OSError:
            real = str(path)
        if real in visited:
            return
        visited.add(real)
        name_file = path / 'name'
        if name_file.exists():
            out.append((path, parent, depth))
            parent_here = str(path)
        else:
            parent_here = parent
        try:
            children = [Path(e.path) for e in os.scandir(path) if e.is_dir(follow_symlinks=True)]
        except OSError:
            children = []
        for child in sorted(children, key=lambda p: natural_key(p.name)):
            walk(child, parent_here, depth + 1)

    for entry in _glob_dirs(root, '*'):
        walk(entry, None, 0)
    return out


def _count_constraints(path: Path):
    count = 0
    try:
        for p in path.glob('constraint_*_name'):
            if re.match(r'constraint_\d+_name$', p.name):
                count += 1
    except OSError:
        pass
    return count


def discover_powercap_domains():
    rows = []
    for path, parent, depth in _walk_powercap_domains(POWERCAP_ROOT):
        name = state_text(source_value(path / 'name'))
        energy = int_value(source_value(path / 'energy_uj'))
        maxrange = int_value(source_value(path / 'max_energy_range_uj'))
        enabled = int_value(source_value(path / 'enabled'))
        rows.append({
            'id': str(path),
            'name': name if name not in ('Not exposed','(empty)') else path.name,
            'path': str(path),
            'parent_path': parent or '',
            'depth': depth,
            'enabled_raw': enabled,
            'enabled': ('Yes' if enabled == 1 else 'No') if enabled is not None else '—',
            'energy_raw': energy,
            'energy': format_micro(energy, 'uJ') if energy is not None else '—',
            'max_energy_raw': maxrange,
            'max_energy': format_micro(maxrange, 'uJ') if maxrange is not None else '—',
            'constraint_count': _count_constraints(path),
            'acquired_epoch': time.time(),
        })
    return rows


def powercap_details(record):
    path = Path(record['path'])
    known = {'name','enabled','energy_uj','max_energy_range_uj','power_uw'}
    files = {name: source_value(path / name) for name in sorted(known)}
    indexes = set()
    try:
        for p in path.glob('constraint_*_name'):
            m = re.match(r'constraint_(\d+)_name$', p.name)
            if m:
                indexes.add(int(m.group(1)))
    except OSError:
        pass
    constraints = []
    suffixes = ('name','power_limit_uw','time_window_us','max_power_uw','min_power_uw','max_time_window_us','min_time_window_us')
    for idx in sorted(indexes):
        row = {'index': idx}
        for suffix in suffixes:
            row[suffix] = source_value(path / f'constraint_{idx}_{suffix}')
        constraints.append(row)
    constraint_names = {f'constraint_{idx}_{suffix}' for idx in indexes for suffix in suffixes}
    extras = _additional_simple_files(path, known=known | constraint_names)
    return {'record': record, 'files': files, 'constraints': constraints, 'extras': extras, 'acquired_epoch': time.time()}


def _additional_simple_files(path: Path, known, max_files=80):
    rows = []
    try:
        entries = sorted([p for p in path.iterdir() if p.is_file() and p.name not in known], key=lambda p: natural_key(p.name))
    except OSError:
        return rows
    for p in entries[:max_files]:
        val = source_value(p)
        if val.get('state') == 'ok':
            text = val.get('value','')
            if len(text) > 500:
                text = text[:500] + '…'
            rows.append({'name': p.name, 'value': text, 'path': str(p), 'state': 'ok'})
        else:
            rows.append({'name': p.name, 'value': state_text(val), 'path': str(p), 'state': val.get('state')})
    return rows


def snapshot_all_counts():
    return {
        'thermal_zones': len(discover_thermal_zones()),
        'cooling_devices': len(discover_cooling_devices()),
        'cpufreq_policies': len(discover_cpufreq_policies()),
        'power_supplies': len(discover_power_supplies()),
        'powercap_domains': len(discover_powercap_domains()),
    }
