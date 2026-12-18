#!/usr/bin/python3
"""Install only LightDM appearance; never restart the display manager."""
import argparse
import configparser
from datetime import datetime
import io
import json
import os
from pathlib import Path
import shutil
import sys

BASE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--root', type=Path, default=Path('/'), help='Stage into another root for verification')
parser.add_argument('--restore', help='Restore a backup timestamp created by this installer')
args = parser.parse_args()
root = args.root.resolve()
if root == Path('/') and os.geteuid() != 0:
    sys.exit('System configuration needs administrator access. Run this script with sudo.')


def target(path):
    return root / path.lstrip('/')


backups = target('/var/backups/sky-login')
if args.restore:
    if '/' in args.restore or args.restore in ('.', '..'):
        sys.exit('Use the backup timestamp only.')
    backup = backups / args.restore
    manifest = json.loads((backup / 'manifest.json').read_text())
    for path, existed in manifest.items():
        dest = target(path)
        if existed:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup / path.lstrip('/'), dest)
        else:
            dest.unlink(missing_ok=True)
    print('Restored login appearance. It takes effect at the next login.')
    sys.exit()

config_path = target('/etc/lightdm/lightdm-gtk-greeter.conf')
config = configparser.ConfigParser(interpolation=None, strict=False)
if config_path.exists():
    config.read(config_path)
if not config.has_section('greeter'):
    config.add_section('greeter')
config['greeter'].update({
    'background': '/usr/share/backgrounds/sky-login/blue-alpine-lake.jpg',
    'user-background': 'false',
    'theme-name': 'Sky-Login',
    'icon-theme-name': 'Adwaita',
    'font-name': 'Adwaita Sans 11',
    'xft-antialias': 'true',
    'position': '50%,center 50%,center',
    'hide-user-image': 'true',
    'panel-position': 'top',
    'indicators': '~spacer;~clock;~spacer;~layout;~session;~power',
    'clock-format': '%a %d %b  %H:%M',
    'transition-duration': '0',
})
stream = io.StringIO()
config.write(stream, space_around_delimiters=False)
files = {
    '/usr/share/backgrounds/sky-login/blue-alpine-lake.jpg': BASE / 'blue-alpine-lake.jpg',
    '/usr/share/themes/Sky-Login/index.theme': BASE / 'Sky-Login/index.theme',
    '/usr/share/themes/Sky-Login/gtk-3.0/gtk.css': BASE / 'Sky-Login/gtk-3.0/gtk.css',
}
for source in files.values():
    if not source.is_file():
        sys.exit('Missing input: ' + str(source))
stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
backup = backups / stamp
backup.mkdir(parents=True, mode=0o700)
manifest = {}
for path in [*files, '/etc/lightdm/lightdm-gtk-greeter.conf']:
    dest = target(path)
    manifest[path] = dest.exists()
    if dest.exists():
        saved = backup / path.lstrip('/')
        saved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dest, saved)
(backup / 'manifest.json').write_text(json.dumps(manifest, indent=2))
for path, source in files.items():
    dest = target(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    dest.chmod(0o644)
config_path.parent.mkdir(parents=True, exist_ok=True)
temporary = config_path.with_suffix('.sky-tmp')
temporary.write_text(stream.getvalue())
temporary.chmod(0o644)
temporary.replace(config_path)
print('Login appearance installed; active desktop session was left running.')
print('Backup: ' + str(backup))
print('The centered login card takes effect at the next login.')
