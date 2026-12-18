#!/usr/bin/python3
"""Restore the configuration captured before the Sakura desktop install."""
import json
import os
from pathlib import Path
import shutil
import subprocess

home = Path.home()
root = home / '.config/desktop-theme'
backup = Path((root / 'latest-backup').read_text().strip())
for entry in json.loads((backup / 'manifest.json').read_text()):
    relative = Path(entry['path'])
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('Invalid backup path')
    destination = home / relative
    if entry['existed']:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup / relative, destination)
    elif destination.is_file():
        destination.unlink()
settings = backup / 'gsettings.json'
if settings.exists():
    for key, value in json.loads(settings.read_text()).items():
        subprocess.run(['gsettings', 'set', 'org.gnome.desktop.interface', key, value], check=True)
if os.environ.get('SWAYSOCK'):
    subprocess.run(['swaymsg', 'gaps inner all set 0; gaps outer all set 0; [all] border none; reload'], check=True)
subprocess.run(['makoctl', 'reload'], check=False)
subprocess.run(['pkill', '-USR2', '-x', 'waybar'], check=False)
subprocess.run(['pkill', '-USR1', '-x', 'kitty'], check=False)
music = home / '.config/waybar/music-island.py'
if music.exists() and os.environ.get('SWAYSOCK'):
    subprocess.run(['/usr/bin/python3', str(music), '--quit'], check=False, stderr=subprocess.DEVNULL)
    import time
    time.sleep(.3)
    subprocess.Popen(['/usr/bin/python3', str(music)], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
print('Restored desktop configuration from', backup)
