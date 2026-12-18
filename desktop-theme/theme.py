#!/usr/bin/python3
"""Apply the fixed dark desktop with solid black surfaces."""
import argparse
import configparser
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess

HOME = Path.home()
CONFIG = HOME / '.config'
ROOT = CONFIG / 'desktop-theme'
BAR = CONFIG / 'waybar'
MOODS = ('subtle',)
NAMES = {'subtle': 'Sky Terminal'}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name('.' + path.name + '.tmp')
    temporary.write_text(text)
    temporary.replace(path)


def command(args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=8)
        if result.returncode:
            return False
        if args[0] == 'swaymsg':
            response = json.loads(result.stdout)
            return all(item.get('success', False) for item in response)
        return True
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return False


def gtk_settings(version, light, icons):
    path = CONFIG / f'gtk-{version}.0/settings.ini'
    settings = configparser.ConfigParser(interpolation=None)
    settings.optionxform = str
    if path.exists():
        settings.read(path)
    if not settings.has_section('Settings'):
        settings.add_section('Settings')
    values = {'gtk-theme-name': 'Arc' if light else 'Arc-Dark',
              'gtk-icon-theme-name': icons, 'gtk-font-name': 'Adwaita Sans Medium 11',
              'gtk-application-prefer-dark-theme': '0' if light else '1',
              'gtk-enable-animations': '1'}
    for key, value in values.items():
        settings['Settings'][key] = value
    with path.open('w') as stream:
        settings.write(stream, space_around_delimiters=False)


def folder_icons(mood, colors):
    """Sky blue folders and document icons; app logos inherit Adwaita."""
    name = 'Sky-Terminal'
    base = HOME / '.local/share/icons' / name
    write(base / 'index.theme', f'[Icon Theme]\nName={name}\nComment=Sky blue folded folders and document icons\nInherits=Adwaita,hicolor\nDirectories=scalable/places,scalable/mimetypes\n\n[scalable/places]\nSize=64\nType=Scalable\nMinSize=16\nMaxSize=256\nContext=Places\n\n[scalable/mimetypes]\nSize=64\nType=Scalable\nMinSize=16\nMaxSize=256\nContext=MimeTypes\n')
    marks = {
        'folder': '',
        'folder-documents': '<rect x="25" y="29" width="15" height="20" rx="3" fill="none" stroke="currentColor" stroke-width="2"/><path d="M29 35h7m-7 5h7m-7 5h5" fill="none" stroke="currentColor" stroke-width="1.5"/>',
        'folder-download': '<path d="M32 29v14m-6-6 6 6 6-6m-15 8v4h18v-4" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>',
        'folder-music': '<path d="M30 43V31l12-3v12m-12-5 12-3" fill="none" stroke="currentColor" stroke-width="3"/><ellipse cx="26" cy="44" rx="5" ry="4"/><ellipse cx="38" cy="41" rx="5" ry="4"/>',
        'folder-pictures': '<rect x="22" y="30" width="23" height="18" rx="3" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="38" cy="35" r="2.5"/><path d="M24 45l7-8 6 6 3-3 3 5z"/>',
        'folder-videos': '<rect x="23" y="31" width="22" height="17" rx="4" fill="none" stroke="currentColor" stroke-width="2"/><path d="M31 35l8 5-8 5z"/>',
        'user-home': '<path d="M22 39l11-10 11 10m-19-3v13h16V36" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linejoin="round"/><rect x="30" y="41" width="6" height="8" rx="1"/>',
    }
    for filename, mark in marks.items():
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64"><path d="M6 20v-4a4 4 0 0 1 4-4h14l7 7h23a4 4 0 0 1 4 4v25a5 5 0 0 1-5 5H11a5 5 0 0 1-5-5z" fill="#17364d" stroke="{colors["lavender"]}" stroke-width="1.2"/><path d="M14 24h35v20H14z" fill="#e5f4ff"/><path d="M7 29h50a2 2 0 0 1 2 2l-4 20a4 4 0 0 1-4 3H13a4 4 0 0 1-4-3L5 32a2 2 0 0 1 2-3z" fill="{colors["selected_bg"]}"/><path d="M9 29h46" stroke="#d5efff" stroke-width="1.2"/><g fill="{colors["selected_text"]}" color="{colors["selected_text"]}">{mark}</g></svg>'
        write(base / f'scalable/places/{filename}.svg', svg + '\n')
    for alias, target in {'folder-downloads': 'folder-download', 'folder-open': 'folder',
                          'folder-remote': 'folder', 'folder-publicshare': 'folder',
                          'folder-templates': 'folder-documents', 'user-desktop': 'user-home'}.items():
        write(base / f'scalable/places/{alias}.svg', (base / f'scalable/places/{target}.svg').read_text())
    documents = {
        'text-x-generic': '<path d="M22 29h20m-20 7h20m-20 7h14"/>',
        'application-x-generic': '<path d="M23 31h18v15H23zM26 27h12"/>',
        'application-pdf': '<text x="32" y="42" text-anchor="middle" font-family="sans-serif" font-size="12" font-weight="bold" fill="currentColor" stroke="none">PDF</text>',
        'application-msword': '<text x="32" y="43" text-anchor="middle" font-family="sans-serif" font-size="23" font-weight="bold" fill="currentColor" stroke="none">W</text>',
        'application-vnd.ms-excel': '<path d="M22 28h20v20H22zm0 7h20m-20 6h20m-13-13v20"/>',
        'application-vnd.ms-powerpoint': '<path d="M21 28h22v15H21zm11 15v6m-6 0h12"/><path d="m29 32 8 4-8 4z" fill="currentColor" stroke="none"/>',
        'application-x-archive': '<path d="M24 26h16v23H24zM29 27h6m-6 5h6m-6 5h6m-6 5h6"/>',
        'image-x-generic': '<path d="M21 28h22v19H21zm0 15 7-8 6 6 4-4 5 6"/><circle cx="37" cy="33" r="2" fill="currentColor" stroke="none"/>',
        'audio-x-generic': '<path d="M29 43V29l12-3v14m-12-6 12-3"/><ellipse cx="25" cy="44" rx="4" ry="3" fill="currentColor" stroke="none"/><ellipse cx="37" cy="41" rx="4" ry="3" fill="currentColor" stroke="none"/>',
        'video-x-generic': '<rect x="21" y="28" width="22" height="19"/><path d="m28 32 10 6-10 6z" fill="currentColor" stroke="none"/>',
    }
    for filename, mark in documents.items():
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64"><path d="M16 6h23l11 11v39a2 2 0 0 1-2 2H16a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z" fill="#e5f4ff"/><path d="M39 6v11h11" fill="{colors["selected_bg"]}"/><path d="M15 56h34" stroke="{colors["selected_bg"]}" stroke-width="3"/><g fill="none" stroke="currentColor" color="#17364d" stroke-width="2" stroke-linecap="square" stroke-linejoin="miter">{mark}</g></svg>'
        write(base / f'scalable/mimetypes/{filename}.svg', svg + '\n')
    aliases = {
        'text-plain': 'text-x-generic',
        'application-octet-stream': 'application-x-generic',
        'application-vnd.openxmlformats-officedocument.wordprocessingml.document': 'application-msword',
        'application-vnd.oasis.opendocument.text': 'application-msword',
        'application-vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'application-vnd.ms-excel',
        'application-vnd.openxmlformats-officedocument.presentationml.presentation': 'application-vnd.ms-powerpoint',
        'application-zip': 'application-x-archive', 'application-x-7z-compressed': 'application-x-archive',
        'application-vnd.rar': 'application-x-archive', 'application-x-tar': 'application-x-archive',
    }
    for alias, target in aliases.items():
        write(base / f'scalable/mimetypes/{alias}.svg', (base / f'scalable/mimetypes/{target}.svg').read_text())
    return name


def generate(mood):
    source = BAR / f'themes/{mood}.css'
    text = source.read_text()
    c = dict(re.findall(r'@define-color\s+(\w+)\s+(#[0-9a-fA-F]{6})\s*;', text))
    write(BAR / 'theme.css', text)
    write(BAR / 'sky-theme.css', text)
    palette = '* {\n' + ''.join(f'    {key.replace("_", "-")}: {value};\n' for key, value in c.items()) + '}\n'
    write(CONFIG / 'rofi/palette.rasi', palette)
    icons = folder_icons(mood, c)
    light = False
    for version in (3, 4):
        gtk_settings(version, light, icons)
    common = '\n'.join(f'@define-color {key} {value};' for key, value in {
        'theme_bg_color': c['surface'], 'theme_fg_color': c['text'],
        'theme_base_color': c['surface_top'], 'theme_text_color': c['text'],
        'theme_selected_bg_color': c['selected_bg'], 'theme_selected_fg_color': c['selected_text'],
        'window_bg_color': c['surface'], 'window_fg_color': c['text'],
        'view_bg_color': c['surface_top'], 'view_fg_color': c['text'],
        'headerbar_bg_color': c['audio_bg'], 'headerbar_fg_color': c['text'],
        'popover_bg_color': c['surface_top'], 'popover_fg_color': c['text'],
        'card_bg_color': c['surface_top'], 'card_fg_color': c['text'],
        'accent_bg_color': c['selected_bg'], 'accent_fg_color': c['selected_text'],
        'accent_color': c['blush']}.items())
    gtk_css = common + f'''\n/* Sky Terminal: clear boundaries, flat controls and legible selections. */
* {{ background-image: none; }}
window, window.background, dialog, .background, .view, scrolledwindow, listview,
columnview, treeview, textview, textview text, .sidebar, .navigation-sidebar,
placessidebar, notebook > header {{ background-image: none; background-color: {c['surface']}; color: {c['text']}; }}
headerbar, .titlebar {{ background-image: none; background-color: {c['surface']}; color: {c['text']}; border-bottom: 1px solid {c['outline']}; }}
popover, menu, tooltip {{ background-image: none; background-color: {c['surface']}; color: {c['text']}; border: 1px solid {c['outline']}; border-radius: 0; }}
button {{ background-image: none; background-color: transparent; color: {c['text']}; border-radius: 2px; border-color: transparent; box-shadow: none; }}
button:hover {{ background-color: #102a3e; border-color: {c['outline']}; }}
button:checked, button.suggested-action, row:selected, selection {{ background-color: {c['selected_bg']}; color: {c['selected_text']}; }}
button:disabled {{ color: #5e7185; }}
entry, searchentry {{ background-image: none; border-radius: 2px; border: 1px solid {c['outline']}; background-color: {c['surface']}; color: {c['text']}; box-shadow: none; }}
entry:focus, searchentry:focus {{ border-color: {c['blush']}; }}
switch:checked, scale highlight, progressbar progress {{ background-color: {c['selected_bg']}; border-color: {c['blush']}; }}
placessidebar {{ border-right: 1px solid {c['outline']}; }}
placessidebar row {{ padding: 6px 10px; border-bottom: 1px solid #101f2c; border-radius: 0; }}
placessidebar row:hover {{ background-color: #102a3e; }}
placessidebar row:selected {{ background-color: #17364d; color: {c['text']}; border-left: 3px solid {c['blush']}; }}
placessidebar row:selected label, placessidebar row:selected image {{ color: {c['text']}; }}
.nautilus-list-view columnview > listview > row {{ border-bottom: 1px solid #142535; }}
.nautilus-list-view columnview > listview > row:selected {{ background-color: #17364d; color: {c['text']}; border-bottom-color: {c['blush']}; }}
.nautilus-grid-view gridview > child:selected {{ background-color: #17364d; color: {c['text']}; outline: 1px solid {c['blush']}; border-radius: 2px; }}
.nautilus-grid-view gridview > child:selected label {{ color: {c['text']}; }}
'''
    for version in (3, 4):
        content = gtk_css
        if version == 4:
            content += '''
/* Larger controls only in Nautilus; keep other applications at their own sizes. */
window.nautilus-window headerbar button {
    min-width: 28px;
    min-height: 28px;
    padding: 7px;
}
window.nautilus-window headerbar button image { -gtk-icon-size: 20px; }
window.nautilus-window .nautilus-pathbar button {
    min-height: 30px;
    padding: 6px 10px;
}
window.nautilus-window placessidebar row { min-height: 32px; }

/* File/folder entries are separate from the toolbar controls above. */
window.nautilus-window .nautilus-list-view { font-size: 16px; }
window.nautilus-window .nautilus-list-view columnview > listview > row {
    min-height: 72px;
}
'''
        write(CONFIG / f'gtk-{version}.0/gtk.css', content)
    terminal = {'background': c['surface'], 'foreground': c['text'],
                'selection_background': '#414861', 'selection_foreground': c['text'],
                'cursor': c['lavender'], 'cursor_text_color': c['surface'],
                'url_color': c['lavender'], 'active_border_color': c['blush'],
                'inactive_border_color': c['outline'], 'bell_border_color': c['peach'],
                'active_tab_background': c['audio_bg'], 'active_tab_foreground': c['lavender'],
                'inactive_tab_background': c['audio_bg'], 'inactive_tab_foreground': c['muted'],
                'tab_bar_background': c['surface'], 'mark1_background': c['blush'],
                'mark1_foreground': c['selected_text']}
    ansi = [c['surface'], '#e8a5b1', c['mint'], c['peach'], '#a4bde3', c['blush'], '#9dcfd8', c['text'],
            c['muted'], '#efb4be', '#b5dcc8', '#ead1b0', '#b8cbef', '#e2beda', '#b3dfe5', '#f4f3fc']
    terminal.update({f'color{i}': color for i, color in enumerate(ansi)})
    write(CONFIG / 'kitty/theme.conf', '\n'.join(f'{key} {value}' for key, value in terminal.items()) + '\n')
    write(CONFIG / 'mako/theme.conf', f'background-color={c["surface"]}ee\ntext-color={c["text"]}\nborder-color={c["lavender"]}66\nprogress-color=over {c["selected_bg"]}44\n\n[urgency=critical]\nborder-color={c["peach"]}\ndefault-timeout=0\n')
    sway = f'''# Fixed dark desktop. Generated by desktop-theme/theme.py.
gaps inner 0
gaps outer 0
default_border none
default_floating_border none
smart_borders on
client.focused {c['blush']} {c['audio_bg']} {c['text']} {c['lavender']} {c['blush']}
client.focused_inactive {c['outline']} {c['surface']} {c['muted']} {c['outline']} {c['outline']}
client.unfocused {c['outline']} {c['surface']} {c['muted']} {c['outline']} {c['outline']}
client.urgent {c['peach']} {c['surface']} {c['text']} {c['peach']} {c['peach']}
client.background {c['surface']}
output * bg #000000 solid_color
'''
    write(CONFIG / 'sway/theme.conf', sway)
    lock = {'color': '000000', 'font': 'Adwaita Sans', 'font-size': '20',
            'indicator-radius': '62', 'indicator-thickness': '6',
            'inside-color': c['surface'][1:] + 'dd', 'ring-color': c['outline'][1:],
            'key-hl-color': c['blush'][1:], 'bs-hl-color': c['lavender'][1:],
            'inside-ver-color': c['audio_bg'][1:] + 'ee', 'ring-ver-color': c['lavender'][1:],
            'inside-wrong-color': c['surface'][1:] + 'ee', 'ring-wrong-color': c['peach'][1:],
            'text-color': c['text'][1:], 'text-ver-color': c['text'][1:], 'text-wrong-color': c['peach'][1:],
            'line-color': '00000000', 'separator-color': '00000000'}
    write(CONFIG / 'swaylock/config', 'ignore-empty-password\nshow-failed-attempts\n' + '\n'.join(f'{key}={value}' for key, value in lock.items()) + '\n')
    write(BAR / '.theme-state', mood + '\n')
    (BAR / 'style.css').touch()
    return c, light, icons


def apply(mood, colors, light, icons):
    failures = []
    if os.environ.get('SWAYSOCK'):
        # Sourcing only the theme avoids repeating the session's autostart commands.
        commands = [line for line in (CONFIG / 'sway/theme.conf').read_text().splitlines()
                    if line and not line.startswith('#')]
        commands += ['gaps inner all set 0', 'gaps outer all set 0', '[all] border none']
        if not command(['swaymsg', '; '.join(commands)]):
            failures.append('Sway live appearance')
    settings = {'gtk-theme': 'Arc' if light else 'Arc-Dark', 'icon-theme': icons,
                'color-scheme': 'prefer-light' if light else 'prefer-dark', 'font-name': 'Adwaita Sans Medium 11',
                'enable-animations': 'true'}
    for key, value in settings.items():
        if not command(['gsettings', 'set', 'org.gnome.desktop.interface', key, value]):
            failures.append('GTK setting ' + key)
    if shutil.which('makoctl') and not command(['makoctl', 'reload']):
        failures.append('Mako reload')
    # Kitty supports a reload signal. Touching its config also reloads future tabs.
    try:
        pids = subprocess.run(['pgrep', '-x', 'kitty'], capture_output=True, text=True, timeout=3)
        for pid in pids.stdout.split():
            os.kill(int(pid), signal.SIGUSR1)
    except (OSError, subprocess.TimeoutExpired):
        failures.append('Kitty live reload')
    if failures:
        print('Saved theme; could not refresh: ' + ', '.join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mood', choices=(*MOODS, 'dark', 'next', 'current'), nargs='?', default='dark')
    parser.add_argument('--prepare', action='store_true', help='Generate files without contacting the running desktop')
    args = parser.parse_args()
    if args.mood == 'current':
        print('dark')
        return
    # Keep the old "next" entry point harmless if an old shortcut is invoked.
    mood = 'subtle'
    colors, light, icons = generate(mood)
    if not args.prepare:
        apply(mood, colors, light, icons)
    print(NAMES[mood] + ' · dark')


if __name__ == '__main__':
    main()
