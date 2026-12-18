#!/usr/bin/python3
"""Private, read-only Google Calendar subscription for the Waybar dropdown."""
from __future__ import annotations
import argparse
from datetime import date, datetime, time, timedelta
import fcntl
import json
import os
from pathlib import Path
import sys
import threading
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / 'calendar-lib'))
from icalendar import Calendar
import recurring_ical_events

CONFIG_DIR = Path.home() / '.config' / 'waybar' / 'calendar'
CACHE_DIR = Path.home() / '.cache' / 'waybar-calendar'
CONFIG = CONFIG_DIR / 'subscription.json'
CACHE = CACHE_DIR / 'agenda.json'


def private_dir(path):
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.chmod(0o700)


def write_private(path, value):
    private_dir(path.parent)
    temporary = path.with_name(path.name + '.new')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(value, stream, ensure_ascii=False)
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def read_json(path, default=None):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default if default is not None else {}


def validate_url(url):
    parsed = urlparse(url)
    if (parsed.scheme != 'https' or parsed.hostname != 'calendar.google.com'
            or parsed.username or parsed.password or parsed.port not in (None, 443)
            or not parsed.path.startswith('/calendar/ical/')
            or not parsed.path.endswith('.ics') or parsed.fragment):
        raise ValueError('Use the iCal link from Google Calendar → Settings → Integrate calendar.')
    return url


class GoogleRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url):
    validate_url(url)
    request = Request(url, headers={'User-Agent': 'Waybar-Calendar/1.0', 'Accept': 'text/calendar'})
    with build_opener(GoogleRedirects()).open(request, timeout=20) as response:
        content = response.read(16 * 1024 * 1024 + 1)
    if len(content) > 16 * 1024 * 1024 or b'BEGIN:VCALENDAR' not in content[:1024]:
        raise ValueError('The link did not return a valid calendar. Check the private iCal address.')
    return content


def local_datetime(value):
    # astimezone() consults the system timezone at the event's date (including DST).
    if isinstance(value, datetime):
        return value.astimezone()
    return datetime.combine(value, time.min).astimezone()


def parse_events(content, today=None):
    today = today or date.today()
    first, last = today - timedelta(days=400), today + timedelta(days=800)
    calendar = Calendar.from_ical(content)
    occurrences = recurring_ical_events.of(calendar).between(first, last)
    events = []
    for event in occurrences:
        if str(event.get('STATUS', '')).upper() == 'CANCELLED' or 'DTSTART' not in event:
            continue
        start_raw = event.decoded('DTSTART')
        all_day = not isinstance(start_raw, datetime)
        end_raw = event.decoded('DTEND', None)
        if end_raw is None:
            duration = event.decoded('DURATION', timedelta(days=1) if all_day else timedelta())
            end_raw = start_raw + duration
        start = local_datetime(start_raw)
        end = local_datetime(end_raw)
        if end < start:
            end = start
        # ICS end dates are exclusive, including multi-day and all-day events.
        final_day = (end - timedelta(microseconds=1)).date() if end > start else start.date()
        if all_day:
            label = 'All day'
        elif start.date() != final_day:
            label = start.strftime('%d %b %H:%M') + ' – ' + end.strftime('%d %b %H:%M')
        else:
            label = start.strftime('%H:%M') + (' – ' + end.strftime('%H:%M') if end > start else '')
        events.append({
            'summary': str(event.get('SUMMARY', 'Untitled event'))[:500],
            'start_date': start.date().isoformat(), 'end_date': final_day.isoformat(),
            'time': label, 'all_day': all_day,
            'location': str(event.get('LOCATION', ''))[:500],
            'sort': start.timestamp(),
        })
        if len(events) > 20000:
            raise ValueError('This calendar has too many occurrences for the local agenda.')
    events.sort(key=lambda e: (e['start_date'], not e['all_day'], e['sort'], e['summary']))
    return {'events': events, 'range_start': first.isoformat(), 'range_end': last.isoformat(),
            'calendar_name': str(calendar.get('X-WR-CALNAME', 'Google Calendar'))[:100]}


def sync(force=False, url=None):
    private_dir(CACHE_DIR)
    with (CACHE_DIR / 'sync.lock').open('w') as lock:
        os.chmod(CACHE_DIR / 'sync.lock', 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return None
        config = read_json(CONFIG)
        address = url or config.get('url')
        if not address:
            write_private(CACHE, {'status': 'not_connected', 'events': []})
            return None
        previous = read_json(CACHE)
        if not force and datetime.now().timestamp() - previous.get('attempted_at', 0) < 300:
            return previous
        now = datetime.now().timestamp()
        try:
            content = download(address)
            snapshot = parse_events(content)
            snapshot.update(status='ready', last_sync=now, attempted_at=now)
            if not url and read_json(CONFIG).get('url') != address:
                return None
            if url:
                write_private(CONFIG, {'url': address})
            write_private(CACHE, snapshot)
            return snapshot
        except Exception:
            # Do not include exceptions: HTTP errors can contain the private feed URL.
            if url:
                raise ValueError('Could not read this calendar. Check the link and your connection.') from None
            if read_json(CONFIG).get('url') != address:
                return None
            previous.update(status='offline', attempted_at=now)
            previous.setdefault('events', [])
            write_private(CACHE, previous)
            return previous


def connect_dialog():
    import gi
    gi.require_version('Gtk', '3.0')
    from gi.repository import Gtk, Gdk, Gio, GLib
    private_dir(CONFIG_DIR)
    setup_lock = (CONFIG_DIR / 'setup.lock').open('w')
    os.chmod(CONFIG_DIR / 'setup.lock', 0o600)
    try:
        fcntl.flock(setup_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    dialog = Gtk.Dialog(title='Connect Google Calendar')
    dialog.set_wmclass('waybar-calendar-setup', 'WaybarCalendarSetup')
    dialog.set_default_size(480, 380)
    dialog.set_resizable(False)
    dialog.set_position(Gtk.WindowPosition.CENTER)
    css = Gtk.CssProvider()
    css.load_from_data(b'''
    window { font-family: "JetBrainsMono Nerd Font Mono"; background: #000000; color: #f2f7fc; }
    label { color: #f2f7fc; }
    entry { background: #080e16; color: #f2f7fc; border: 1px solid #29445c;
      border-radius: 0px; padding: 12px; }
    button { background: #080e16; color: #f2f7fc; border: none;
      border-radius: 0px; padding: 9px 14px; box-shadow: none; }
    button:hover { background: #17364d; }
    button.suggested-action { background: #73c7ff; color: #000000; }
    ''')
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    box = dialog.get_content_area()
    box.set_spacing(14)
    box.set_border_width(24)
    heading = Gtk.Label(xalign=0)
    heading.set_markup('<span size="xx-large" weight="bold">Your day, together.</span>')
    box.pack_start(heading, False, False, 0)
    info = Gtk.Label(label='A read-only connection to your Google Calendar.\nYour private link is saved only on this computer.', xalign=0)
    info.set_line_wrap(True)
    box.pack_start(info, False, False, 0)
    instructions = Gtk.Label(label='In Google Calendar settings, select your calendar, then\nIntegrate calendar → Secret address in iCal format.', xalign=0)
    instructions.set_line_wrap(True)
    box.pack_start(instructions, False, False, 0)
    settings = Gtk.LinkButton.new_with_label('https://calendar.google.com/calendar/u/0/r/settings', 'Open Google Calendar settings ↗')
    settings.set_halign(Gtk.Align.START)
    box.pack_start(settings, False, False, 0)
    entry = Gtk.Entry()
    entry.set_placeholder_text('Paste your private iCal link')
    entry.set_visibility(False)
    entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
    box.pack_start(entry, False, False, 0)
    show = Gtk.CheckButton(label='Show link')
    show.connect('toggled', lambda button: entry.set_visibility(button.get_active()))
    box.pack_start(show, False, False, 0)
    status = Gtk.Label(xalign=0)
    status.set_line_wrap(True)
    if CONFIG.exists():
        status.set_text('A calendar is already connected. Paste a new link to replace it.')
    box.pack_start(status, False, False, 0)
    cancel = dialog.add_button('Cancel', Gtk.ResponseType.CANCEL)
    if CONFIG.exists():
        dialog.add_button('Disconnect', 2)
    connect = dialog.add_button('Connect calendar', Gtk.ResponseType.OK)
    connect.get_style_context().add_class('suggested-action')
    busy = False

    def done(error):
        nonlocal busy
        busy = False
        connect.set_sensitive(True)
        cancel.set_sensitive(True)
        entry.set_sensitive(True)
        if error:
            status.set_text(error)
        else:
            dialog.destroy()
            Gtk.main_quit()
        return False

    def worker(url):
        try:
            result = sync(force=True, url=url)
            error = None if result else 'Another sync is running. Please try again in a moment.'
        except ValueError as exc:
            error = str(exc)
        GLib.idle_add(done, error)

    def response(_dialog, response_id):
        nonlocal busy
        if busy:
            return
        if response_id == 2:
            CONFIG.unlink(missing_ok=True)
            write_private(CACHE, {'status': 'not_connected', 'events': []})
        elif response_id == Gtk.ResponseType.OK:
            try:
                url = validate_url(entry.get_text().strip())
            except ValueError as exc:
                status.set_text(str(exc))
                return
            busy = True
            connect.set_sensitive(False)
            cancel.set_sensitive(False)
            entry.set_sensitive(False)
            status.set_text('Connecting and reading your calendar…')
            threading.Thread(target=worker, args=(url,), daemon=True).start()
            return
        dialog.destroy()
        Gtk.main_quit()

    dialog.connect('response', response)
    dialog.connect('delete-event', lambda *_: busy)
    dialog.connect('destroy', lambda *_: Gtk.main_quit())
    dialog.show_all()
    Gtk.main()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--connect', action='store_true')
    parser.add_argument('--force', action='store_true')
    parser.add_argument('--sync', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    if args.connect:
        connect_dialog()
    else:
        sync(force=args.force)


if __name__ == '__main__':
    main()
