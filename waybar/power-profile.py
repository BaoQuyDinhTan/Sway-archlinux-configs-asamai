#!/usr/bin/python3
"""Waybar power profiles: left-click chooses, right-click cycles."""
import html
import json
from pathlib import Path
import re
import subprocess
import sys

LABELS = {
    'power-saver': ('', 'Battery Saver'),
    'balanced': ('', 'Balanced'),
    'performance': ('', 'Performance'),
}


def power(*args):
    return subprocess.check_output(['powerprofilesctl', *args], text=True, timeout=4).strip()


def profiles():
    available = re.findall(r'^\s*\*?\s*(power-saver|balanced|performance):', power('list'), re.M)
    return [profile for profile in LABELS if profile in available]


def choose(active, available):
    rows = [' '.join(LABELS[p]) + ('  ✓' if p == active else '') for p in available]
    result = subprocess.run([
        'rofi', '-no-config', '-theme', str(Path(__file__).with_name('power-menu.rasi')),
        '-dmenu', '-no-custom', '-no-sort', '-format', 'i', '-p', 'Power profile',
        '-selected-row', str(available.index(active) if active in available else 0),
    ], input='\n'.join(rows), capture_output=True, text=True)
    if result.returncode:
        return None
    selection = result.stdout.strip()
    if selection.isdecimal() and int(selection) < len(available):
        return available[int(selection)]
    return None


def main():
    action = '--cycle' in sys.argv or '--menu' in sys.argv
    try:
        active = power('get')
        if action:
            available = profiles()
            if not available:
                raise RuntimeError('No supported power profiles')
            if '--menu' in sys.argv:
                target = choose(active, available)
            else:
                target = available[(available.index(active) + 1) % len(available)] if active in available else available[0]
            if target and target != active:
                subprocess.run(['powerprofilesctl', 'set', target], check=True, timeout=4)
                if power('get') != target:
                    raise RuntimeError('The system did not keep the selected profile')
                # Refresh both monitors immediately, without waiting for polling.
                subprocess.run(['pkill', '-RTMIN+9', '-x', 'waybar'], check=False, timeout=2)
        else:
            icon, name = LABELS.get(active, ('', 'Power'))
            label = f'<span font_family="JetBrainsMono Nerd Font Propo" size="10752" foreground="#f2b8d2">{icon}</span> {name}'
            print(json.dumps({'text': label, 'class': active, 'tooltip':
                '<b>POWER PROFILE</b>\n\nActive: ' + html.escape(name) +
                '\n\nBattery Saver: reduce power use\nBalanced: balance speed and energy'
                '\nPerformance: prioritize speed\n\nLeft-click: choose a profile\nRight-click: cycle available profiles'}))
    except (OSError, subprocess.SubprocessError, RuntimeError) as error:
        if action:
            print(f'Could not change power profile: {error}', file=sys.stderr)
            try:
                subprocess.run(['notify-send', '--app-name=Power profile', 'Power profile',
                                'Could not change the profile. Please try again.'], timeout=3)
            except (OSError, subprocess.SubprocessError):
                pass
            return 1
        print(json.dumps({'text': ' —', 'class': 'unavailable', 'tooltip': 'Power profiles unavailable'}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
