#!/usr/bin/env python3
"""Read and apply the portable macOS preference policy."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys

SWITCH = 'NSGlobalDomain/AppleInterfaceStyleSwitchesAutomatically'
STYLE = 'AppleInterfaceStyle'
SCREEN = 'com.apple.screencapture'
ROOT = Path(__file__).resolve().parents[1]
# Shift, control, option and command are the only modifiers a hot corner accepts.
HOT_CORNER_MODIFIERS = 0x20000 | 0x40000 | 0x80000 | 0x100000
# Documented wvous actions; macOS leaves 8 and 9 unused.
HOT_CORNER_ACTIONS = (0, 1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 13, 14)
# Kinds whose stored integer only ever holds 0 or 1.
BOOLEAN_KINDS = ('bool', 'boolint')
# `defaults write` has no -boolint; the extra kind only tightens validation.
WRITE_FLAGS = {'bool': 'bool', 'boolint': 'int', 'int': 'int', 'number': 'float'}


def run(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.PIPE).strip()


def schema():
    entries = {}
    for line in (ROOT / 'config/macos-preferences.tsv').read_text().splitlines():
        if not line or line.startswith('#'):
            continue
        domain, key, kind, default = line.split('\t')
        if domain + '/' + key in entries:
            raise ValueError(f'Duplicate preference: {domain} {key}')
        if kind not in WRITE_FLAGS:
            raise ValueError(f'Unsupported preference kind: {kind}')
        entries[domain + '/' + key] = (domain, key, kind, int(default))
    return entries


def destination(value):
    if not isinstance(value, str) or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError('Screenshot location must be a plain path')
    expanded = os.path.expanduser(value)
    if not expanded.startswith('/') or Path(expanded) == Path('/'):
        raise ValueError('Screenshot location must be an absolute non-root path')
    return expanded


def fallback_dir():
    """First existing workspace parent from the private, never-projected list."""
    listing = ROOT / 'config/capture-parents.tsv'
    if listing.exists() and not listing.is_symlink():
        for line in listing.read_text().splitlines():
            entry = line.strip()
            if not entry or entry.startswith('#'):
                continue
            parent = Path(os.path.expanduser(entry))
            if parent.is_dir():
                return str(parent / 'Screengrabs')
    return str(Path.home() / 'Desktop/Screengrabs')


def validate(data, entries):
    if not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] not in (1, 2):
        raise ValueError('Unsupported macOS preference snapshot')
    modern = data['version'] == 2
    fields = {'version', 'values', 'screenshot_location'}
    if modern:
        fields.add('appearance')
    if set(data) != fields:
        raise ValueError('Unsupported macOS preference snapshot')
    if not isinstance(data['values'], dict) or set(data['values']) != set(entries):
        raise ValueError('Snapshot keys differ from the supported preference list; retained unchanged')
    for name, value in data['values'].items():
        _, key, kind, _ = entries[name]
        if modern and value is None:
            continue
        if modern and kind == 'number' and type(value) is float and math.isfinite(value) and value >= 0:
            continue
        if type(value) is not int or value < 0 or value > 2**63 - 1:
            raise ValueError(f'Invalid integer preference: {name}')
        if kind in BOOLEAN_KINDS and value not in (0, 1):
            raise ValueError(f'Invalid boolean preference: {name}')
        if key.endswith('-corner') and value not in HOT_CORNER_ACTIONS:
            raise ValueError(f'Unsupported hot-corner action: {name}')
        if key.endswith('-modifier') and (value & ~HOT_CORNER_MODIFIERS):
            raise ValueError(f'Unsupported hot-corner modifier: {name}')
    if modern:
        modes = ('auto',) if data['values'][SWITCH] else ('light', 'dark')
        if data['appearance'] not in modes:
            raise ValueError('Invalid or inconsistent appearance')
    if not modern or data['screenshot_location'] is not None:
        destination(data['screenshot_location'])
    return data


def actual_key(key, major):
    if not key.startswith('@'):
        return key
    # macOS 26 renamed the Control Center visibility prefix.
    return ('NSStatusItem VisibleCC ' if major >= 26 else 'NSStatusItem Visible ') + key[1:]


def read_setting(domain, key):
    """Only a confirmed absent key can become a deletion on restore."""
    try:
        return subprocess.check_output(['defaults', 'read', domain, key], text=True,
                                       stderr=subprocess.PIPE).removesuffix('\n')
    except subprocess.CalledProcessError as error:
        diagnostic = error.stderr.strip()
        if (diagnostic == f"Error: Domain '{domain}' not found."
                or diagnostic.startswith(f"Error: Could not find key '{key}' in domain ")
                or diagnostic.endswith(f', {key}) does not exist')):
            return None
        raise ValueError(f'Could not read {domain} {key}') from None


def read_number(domain, key, kind):
    raw = read_setting(domain, key)
    if raw is None:
        return None
    if kind in BOOLEAN_KINDS:
        if raw.lower() in ('true', 'yes'):
            return 1
        if raw.lower() in ('false', 'no'):
            return 0
    try:
        if kind == 'number' and not raw.isdecimal():
            number = float(raw)
            return int(number) if number.is_integer() else number
        return int(raw)
    except ValueError:
        raise ValueError(f'Invalid numeric preference: {domain} {key}') from None


def read_appearance(switch):
    if switch:
        return 'auto'  # Ignore the changing effective style in automatic mode.
    style = read_setting('NSGlobalDomain', STYLE)
    if style is None or style.lower() == 'light':
        return 'light'
    if style.lower() == 'dark':
        return 'dark'
    raise ValueError('Invalid AppleInterfaceStyle')


def read_location():
    path = read_setting(SCREEN, 'location')
    if path is None:
        return None
    path = destination(path)
    home = str(Path.home())
    return '~/' + path[len(home) + 1:] if path.startswith(home + '/') else path


def effective_dir(location):
    return str(Path.home() / 'Desktop') if location is None else destination(location)


def current(entries, major):
    values = {name: read_number(domain, actual_key(key, major), kind)
              for name, (domain, key, kind, _) in entries.items()}
    return validate({'version': 2, 'values': values, 'appearance': read_appearance(values[SWITCH]),
                     'screenshot_location': read_location()}, entries)


def display(value):
    return '<unset>' if value is None else str(value)


def check(saved, entries, major):
    live = current(entries, major)
    failures = []

    def compare(label, expected, actual):
        if expected == actual:
            print(f'  ✓ {label} = {display(expected)}')
        else:
            failures.append(f'  ✗ {label} expected {display(expected)}, got {display(actual)}')

    for name, (domain, key, _, default) in entries.items():
        value = live['values'][name]
        # Legacy snapshots did not distinguish omitted switches from defaults.
        if value is None and (not saved or saved['version'] == 1):
            if key.startswith('@'):
                value = default
            elif name == SWITCH:
                value = 0
        compare(f'{domain} {actual_key(key, major)}', saved['values'][name] if saved else default, value)
    if saved and saved['version'] == 2:
        compare('appearance', saved['appearance'], live['appearance'])
    expected = os.environ.get('DOTFILES_CAPTURE_DIR') or (saved['screenshot_location'] if saved else fallback_dir())
    actual = live['screenshot_location']
    compare('com.apple.screencapture location', destination(expected) if expected is not None else None,
            destination(actual) if actual is not None else None)
    if failures:
        raise ValueError('\n'.join(failures))


def write_setting(domain, key, flag, value):
    if value is None:
        if read_setting(domain, key) is None:
            return
        command = ['defaults', 'delete', domain, key]
    else:
        rendered = ('true' if value else 'false') if flag == 'bool' else str(value)
        command = ['defaults', 'write', domain, key, '-' + flag, rendered]
    try:
        subprocess.run(command, check=True, stderr=subprocess.PIPE)
    except subprocess.CalledProcessError:
        if domain == 'com.apple.universalaccess':
            print(f'  ⚠ could not write {domain} {key} (Full Disk Access/Accessibility may be required)',
                  file=sys.stderr)
            return
        raise ValueError(f'Could not restore {domain} {key}') from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('check', 'expected', 'capture-dir', 'fallback-dir', 'validate', 'apply'))
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.error('This workflow requires macOS')
    entries = schema()
    snapshot = Path(os.environ.get('DOTFILES_MACOS_PREFERENCES', ROOT / 'config/macos-preferences.json'))
    if snapshot.is_symlink():
        raise ValueError('Preference snapshot must not be a symlink')
    saved = validate(json.loads(snapshot.read_text()), entries) if snapshot.exists() else None
    if args.mode == 'validate':
        return
    if args.mode == 'capture-dir':
        print(effective_dir(saved['screenshot_location']) if saved else '')
        return
    if args.mode == 'fallback-dir':
        print(fallback_dir())
        return
    major = int(run('sw_vers', '-productVersion').split('.')[0])
    if args.mode == 'check':
        check(saved, entries, major)
        return
    if args.mode == 'apply' and not saved:
        return
    for name, (domain, key, kind, default) in entries.items():
        value = saved['values'][name] if saved else default
        key = actual_key(key, major)
        if args.mode == 'expected':
            fallback = default if key.startswith('NSStatusItem Visible') and (not saved or saved['version'] == 1) else ''
            print(f'{domain}\t{key}\t{display(value)}\t{fallback}')
        elif args.dry_run:
            print(f'  would apply saved preference: {domain} {key} = {display(value)}')
        else:
            flag = 'int' if kind == 'number' and type(value) is int else WRITE_FLAGS[kind]
            write_setting(domain, key, flag, value)
    if saved and saved['version'] == 2:
        mode = saved['appearance']
        if args.mode == 'expected':
            if mode != 'auto':
                style = 'Dark' if mode == 'dark' else '<unset>'
                print(f'NSGlobalDomain\t{STYLE}\t{style}\t')
        elif args.dry_run:
            print(f'  appearance = {mode}')
        elif mode != 'auto':
            write_setting('NSGlobalDomain', STYLE, 'string', 'Dark' if mode == 'dark' else None)
    if saved and args.mode == 'apply':
        location = os.environ.get('DOTFILES_CAPTURE_DIR') or saved['screenshot_location']
        path = destination(location) if location is not None else None
        if args.dry_run:
            print(f'  would restore screenshot location = {display(path)}')
        else:
            write_setting(SCREEN, 'location', 'string', path)
            write_setting(SCREEN, 'location-last', 'string', path)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, EOFError, KeyboardInterrupt, subprocess.CalledProcessError) as error:
        # Never echo captured subprocess output: failed preference reads may contain unrelated data.
        print(f'macOS preference operation failed: {error}', file=sys.stderr)
        sys.exit(1)
