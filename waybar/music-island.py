#!/usr/bin/python3
"""A small, event-driven YouTube island for Sway and Firefox."""
import argparse
import fcntl
import math
import os
from pathlib import Path
import re
import signal
import socket
import threading
import time
from urllib.parse import unquote, urlparse
from urllib.request import urlopen

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
gi.require_version('GtkLayerShell', '0.1')
gi.require_version('Playerctl', '2.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, GLibUnix, Gtk, GtkLayerShell, Pango, PangoCairo, Playerctl
import cairo

BASE = Path(__file__).resolve().parent
RUNTIME = Path(os.environ.get('XDG_RUNTIME_DIR', '/tmp')) / 'asamai-music-island'
RUNTIME.mkdir(mode=0o700, exist_ok=True)
SOCKET = RUNTIME / 'control.sock'
ICONS = {'music': '\U000f0387', 'flower': '\U000f024a', 'play': '\U000f040a',
         'pause': '\U000f03e4', 'back': '\U000f0d2a', 'forward': '\U000f0d71'}
COMPACT_WIDTH, COMPACT_HEIGHT = 156, 24
CARD_WIDTH, CARD_HEIGHT = 384, 208
CONTROL_Y = 144
CONTROLS = ((112, 'back', 17), (192, 'play', 22), (272, 'forward', 17))
SEEK_X, SEEK_Y, SEEK_WIDTH = 20, 194, CARD_WIDTH - 40


def media_time(microseconds):
    seconds = max(0, int(microseconds / 1_000_000))
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f'{hours}:{minutes:02}:{seconds:02}' if hours else f'{minutes}:{seconds:02}'


def youtube_url(url):
    host = (urlparse(url).hostname or '').lower()
    return host == 'youtu.be' or host == 'youtube.com' or host.endswith('.youtube.com') or host == 'music.youtube.com'


def rounded(cr, x, y, width, height, radius):
    radius = min(radius, width / 2, height / 2)
    cr.new_sub_path()
    for cx, cy, start in [(x + width - radius, y + radius, -math.pi / 2),
                          (x + width - radius, y + height - radius, 0),
                          (x + radius, y + height - radius, math.pi / 2),
                          (x + radius, y + radius, math.pi)]:
        cr.arc(cx, cy, radius, start, start + math.pi / 2)
    cr.close_path()


class Island:
    def __init__(self):
        self.player = None
        self.players = {}
        self.heard = set()
        self.metadata = {}
        self.progress = 0.0
        self.target = 0.0
        self.animating = False
        self.pinned = False
        self.hovered = False
        self.close_timer = None
        self.tick = None
        self.preview = False
        self.pointer = (-1, -1)
        self.art_key = None
        self.art = None
        self.palette = {}
        self.load_palette()

        self.window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.window.set_name('youtube-island')
        self.window.set_app_paintable(True)
        self.window.set_decorated(False)
        self.window.set_accept_focus(False)
        self.window.set_resizable(True)
        self.window.set_default_size(COMPACT_WIDTH, COMPACT_HEIGHT)
        screen = self.window.get_screen()
        visual = screen.get_rgba_visual()
        if visual:
            self.window.set_visual(visual)
        GtkLayerShell.init_for_window(self.window)
        GtkLayerShell.set_namespace(self.window, 'youtube-island')
        # Stay above normal windows, but let Sway cover the island in fullscreen.
        GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.TOP)
        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.TOP, 0)
        GtkLayerShell.set_exclusive_zone(self.window, -1)
        GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.NONE)
        css = Gtk.CssProvider()
        css.load_from_data(b'window#youtube-island { background: transparent; }')
        self.window.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_size_request(COMPACT_WIDTH, COMPACT_HEIGHT)
        self.canvas.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK |
                               Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK)
        self.canvas.connect('draw', self.draw)
        self.canvas.connect('enter-notify-event', self.enter)
        self.canvas.connect('leave-notify-event', self.leave)
        self.canvas.connect('motion-notify-event', self.motion)
        self.canvas.connect('button-press-event', self.click)
        self.window.add(self.canvas)
        self.canvas.show()
        self.window.connect('destroy', lambda *_: Gtk.main_quit())

        self.manager = Playerctl.PlayerManager()
        self.manager.connect('name-appeared', lambda _, name: self.add_player(name))
        self.manager.connect('player-vanished', self.remove_player)
        for name in self.manager.props.player_names:
            self.add_player(name)
        self.theme_monitor = Gio.File.new_for_path(str(BASE / 'pink-theme.css')).monitor_file(Gio.FileMonitorFlags.NONE, None)
        self.theme_monitor.connect('changed', lambda *_: self.theme_changed())
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        if SOCKET.exists():
            SOCKET.unlink()
        self.sock.bind(str(SOCKET))
        os.chmod(SOCKET, 0o600)
        self.sock.setblocking(False)
        GLib.io_add_watch(self.sock.fileno(), GLib.IO_IN, self.command)
        self.sync()

    def load_palette(self):
        text = (BASE / 'pink-theme.css').read_text()
        for key, value in re.findall(r'@define-color\s+(\w+)\s+#([0-9a-fA-F]{6})\s*;', text):
            self.palette[key] = tuple(int(value[i:i + 2], 16) / 255 for i in (0, 2, 4))

    def theme_changed(self):
        try:
            self.load_palette()
            self.canvas.queue_draw()
        except (OSError, ValueError):
            pass

    def color(self, cr, key, alpha=1):
        cr.set_source_rgba(*self.palette.get(key, (0.9, 0.75, 0.85)), alpha)

    def add_player(self, name):
        if name.name != 'firefox':
            return
        try:
            player = Playerctl.Player.new_from_name(name)
            self.players[player.props.player_instance] = player
            metadata = player.props.metadata.unpack() if player.props.metadata else {}
            if youtube_url(metadata.get('xesam:url', '')) and player.props.playback_status != Playerctl.PlaybackStatus.STOPPED:
                self.heard.add(player.props.player_instance)
            player.connect('metadata', lambda *_: self.sync())
            player.connect('playback-status', lambda *_: self.sync())
            player.connect('seeked', lambda *_: self.canvas.queue_draw())
            self.manager.manage_player(player)
            self.sync()
        except GLib.Error:
            pass

    def remove_player(self, _, player):
        key = player.props.player_instance
        self.players.pop(key, None)
        self.heard.discard(key)
        self.sync()

    def sync(self):
        candidates = []
        for key, player in self.players.items():
            metadata = player.props.metadata.unpack() if player.props.metadata else {}
            if not youtube_url(metadata.get('xesam:url', '')):
                self.heard.discard(key)
                continue
            playing = player.props.playback_status == Playerctl.PlaybackStatus.PLAYING
            if playing:
                self.heard.add(key)
            stopped = player.props.playback_status == Playerctl.PlaybackStatus.STOPPED
            if stopped and not self.preview:
                self.heard.discard(key)
            if not stopped and (playing or key in self.heard or self.preview):
                candidates.append((playing, player, metadata))
        if not candidates:
            self.player = None
            self.window.hide()
            self.progress = self.target = 0
            self.window.resize(COMPACT_WIDTH, COMPACT_HEIGHT)
            self.canvas.set_size_request(COMPACT_WIDTH, COMPACT_HEIGHT)
            self.pinned = self.hovered = False
            if self.tick:
                GLib.source_remove(self.tick)
                self.tick = None
            return
        playing, self.player, self.metadata = max(candidates, key=lambda candidate: candidate[0])
        self.load_art(self.metadata.get('mpris:artUrl', ''))
        self.window.show_all()
        if playing and not self.tick:
            self.tick = GLib.timeout_add_seconds(1, self.tick_update)
        elif not playing and self.tick:
            GLib.source_remove(self.tick)
            self.tick = None
        self.canvas.queue_draw()

    def tick_update(self):
        if not self.player:
            self.tick = None
            return False
        self.canvas.queue_draw()
        return True

    def load_art(self, url):
        if url == self.art_key:
            return
        self.art_key = url
        self.art = None
        def worker():
            pixbuf = None
            try:
                parsed = urlparse(url)
                if parsed.scheme == 'file' and parsed.netloc in ('', 'localhost'):
                    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(unquote(parsed.path), 240, 240, True)
                elif parsed.scheme == 'https' and (parsed.hostname or '').endswith(('.ytimg.com', '.ggpht.com', '.googleusercontent.com')):
                    with urlopen(url, timeout=4) as response:
                        data = response.read(5 * 1024 * 1024 + 1)
                    if len(data) <= 5 * 1024 * 1024:
                        stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data))
                        pixbuf = GdkPixbuf.Pixbuf.new_from_stream_at_scale(stream, 240, 240, True, None)
            except (OSError, ValueError, GLib.Error):
                pass
            GLib.idle_add(self.set_art, url, pixbuf)
        threading.Thread(target=worker, daemon=True).start()

    def set_art(self, url, pixbuf):
        if url == self.art_key:
            self.art = pixbuf
            self.canvas.queue_draw()
        return False

    def animate(self, target):
        self.target = target
        if self.animating:
            return
        self.animating = True
        start_value = self.progress
        end_value = target
        started = time.monotonic()
        def frame(_widget, _clock):
            nonlocal start_value, end_value, started
            if self.target != end_value:
                start_value = self.progress
                end_value = self.target
                started = time.monotonic()
            t = min(1, (time.monotonic() - started) / 0.24)
            self.progress = start_value + (end_value - start_value) * (1 - (1 - t) ** 3)
            width = round(COMPACT_WIDTH + (CARD_WIDTH - COMPACT_WIDTH) * self.progress)
            height = round(COMPACT_HEIGHT + (CARD_HEIGHT - COMPACT_HEIGHT) * self.progress)
            self.window.resize(width, height)
            self.canvas.set_size_request(width, height)
            self.canvas.queue_draw()
            if t >= 1:
                self.animating = False
                return False
            return True
        GLib.timeout_add(16, lambda: frame(self.canvas, None))

    def cancel_close(self):
        if self.close_timer:
            GLib.source_remove(self.close_timer)
            self.close_timer = None

    def enter(self, *_):
        self.hovered = True
        self.cancel_close()
        return False

    def leave(self, _widget, event):
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        self.hovered = False
        self.pointer = (-1, -1)
        self.cancel_close()
        def close():
            self.close_timer = None
            if not self.hovered:
                self.pinned = False
                self.animate(0)
            return False
        self.close_timer = GLib.timeout_add(220, close)
        return False

    def motion(self, _widget, event):
        self.pointer = (event.x, event.y)
        self.canvas.queue_draw()
        return False

    def click(self, _widget, event):
        if event.button != 1 or not self.player:
            return False
        if self.progress < 0.98:
            if self.progress < 0.1:
                self.pinned = not self.pinned
                self.animate(1 if self.pinned else 0)
            return True
        if event.y < 32:
            self.pinned = not self.pinned
            self.animate(1 if self.pinned else 0)
            return True
        if SEEK_X <= event.x <= SEEK_X + SEEK_WIDTH and SEEK_Y - 7 <= event.y <= SEEK_Y + 9:
            length = self.metadata.get('mpris:length', 0)
            if length and self.player.props.can_seek:
                fraction = max(0, min(1, (event.x - SEEK_X) / SEEK_WIDTH))
                self.media_action(lambda: self.player.set_position(int(length * fraction)))
        else:
            for cx, key, radius in CONTROLS:
                if math.hypot(event.x - cx, event.y - CONTROL_Y) <= radius + 4:
                    if key == 'play':
                        self.media_action(self.player.play_pause)
                    elif self.player.props.can_seek:
                        offset = -10_000_000 if key == 'back' else 10_000_000
                        self.media_action(lambda: self.player.seek(offset))
                    break
        return True

    def media_action(self, action):
        try:
            action()
        except GLib.Error:
            self.sync()

    def text(self, cr, text, x, y, width, size=12, color='text', bold=False, center=False, icon=False, lines=1):
        layout = PangoCairo.create_layout(cr)
        font = Pango.FontDescription()
        font.set_family('JetBrainsMono Nerd Font Propo' if icon else 'JetBrainsMono Nerd Font Mono')
        font.set_absolute_size(size * Pango.SCALE)
        font.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.MEDIUM)
        layout.set_font_description(font)
        # Metadata may contain explicit newlines. Keep it inside its assigned row.
        layout.set_text(' '.join(str(text).split()), -1)
        layout.set_single_paragraph_mode(True)
        layout.set_width(int(width * Pango.SCALE))
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_height(-lines)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        if center:
            layout.set_alignment(Pango.Alignment.CENTER)
        self.color(cr, color)
        # Pango ellipsizes the prefix; a hard clip also protects adjacent controls.
        cr.save()
        cr.rectangle(x, y, width, math.ceil(size * 1.65) * lines)
        cr.clip()
        cr.move_to(x, y)
        PangoCairo.show_layout(cr, layout)
        cr.restore()

    def artwork(self, cr, x, y, size, radius):
        cr.save()
        rounded(cr, x, y, size, size, radius)
        cr.clip()
        self.color(cr, 'audio_bg')
        cr.paint()
        if self.art:
            width, height = self.art.get_width(), self.art.get_height()
            scale = max(size / width, size / height)
            cr.translate(x + (size - width * scale) / 2, y + (size - height * scale) / 2)
            cr.scale(scale, scale)
            Gdk.cairo_set_source_pixbuf(cr, self.art, 0, 0)
            cr.paint()
        else:
            self.text(cr, ICONS['music'], x, y + size / 4, size, size / 2, 'lavender', center=True, icon=True)
        cr.restore()

    def draw(self, _widget, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        if not self.player:
            return False
        width = self.canvas.get_allocated_width()
        height = self.canvas.get_allocated_height()
        p = self.progress
        radius = 0
        rounded(cr, 0.5, 0.5, width - 1, height - 1, radius)
        cr.set_source_rgb(*self.palette['surface'])
        cr.fill_preserve()
        self.color(cr, 'lavender', 0.70 * p)
        cr.set_line_width(1)
        cr.stroke()
        title = self.metadata.get('xesam:title', 'YouTube music')
        artist = self.metadata.get('xesam:artist', [])
        artist = ', '.join(artist) if isinstance(artist, list) else str(artist)
        playing = self.player.props.playback_status == Playerctl.PlaybackStatus.PLAYING

        cr.save()
        rounded(cr, 1, 1, width - 2, height - 2, max(0, radius - 1))
        cr.clip()
        if p < 0.45:
            cr.push_group()
            self.text(cr, '>', 7, 5, 16, 11, 'mint', center=True)
            self.text(cr, title, 29, 5, COMPACT_WIDTH - 29 - 30, 11, bold=True)
            self.text(cr, ICONS['music'] if playing else ICONS['pause'], width - 22, 5, 16, 12, 'mint', center=True, icon=True)
            cr.set_source_rgb(0.16, 0.27, 0.36)
            cr.set_line_width(1)
            cr.move_to(1.5, 6)
            cr.line_to(1.5, COMPACT_HEIGHT - 6)
            cr.move_to(width - 1.5, 6)
            cr.line_to(width - 1.5, COMPACT_HEIGHT - 6)
            cr.stroke()
            cr.pop_group_to_source()
            cr.paint_with_alpha(max(0, 1 - p / 0.45))
        if p > 0.12:
            cr.push_group()
            self.text(cr, ICONS['music'], 16, 8, 16, 13, 'lavender', icon=True)
            self.text(cr, 'PLAYING' if playing else 'PAUSED', 37, 8, width - 85, 11, 'muted')
            self.text(cr, '×', width - 36, 5, 20, 17, 'muted', center=True)
            self.artwork(cr, 20, 42, 72, 0)
            self.text(cr, title, 108, 42, CARD_WIDTH - 128, 14, bold=True, lines=2)
            self.text(cr, artist or 'YouTube · Firefox', 108, 88, CARD_WIDTH - 128, 12, 'muted')
            for cx, key, r in CONTROLS:
                main = key == 'play'
                glyph = 'pause' if main and playing else key
                hovered = math.hypot(self.pointer[0] - cx, self.pointer[1] - CONTROL_Y) < r + 4
                rounded(cr, cx - r, CONTROL_Y - r, 2 * r, 2 * r, 0)
                self.color(cr, 'selected_bg' if main or hovered else 'audio_bg')
                cr.fill()
                self.text(cr, ICONS[glyph], cx - r, CONTROL_Y - 10, 2 * r, 18 if main else 17,
                          'selected_text' if main or hovered else 'lavender', center=True, icon=True)
                if not main:
                    self.text(cr, '−10s' if key == 'back' else '+10s', cx - 24, 168, 48, 10, 'muted', center=True)
            length = self.metadata.get('mpris:length', 0)
            try:
                position = self.player.get_position() if length else 0
            except GLib.Error:
                position = 0
            self.text(cr, media_time(position), SEEK_X, 178, 78, 10, 'muted')
            self.text(cr, media_time(length) if length else 'live', CARD_WIDTH - 98, 178, 78, 10, 'muted', center=True)
            rounded(cr, SEEK_X, SEEK_Y, SEEK_WIDTH, 4, 2)
            self.color(cr, 'outline')
            cr.fill()
            fraction = max(0, min(1, position / length)) if length else 0
            if fraction:
                rounded(cr, SEEK_X, SEEK_Y, SEEK_WIDTH * fraction, 4, 2)
                self.color(cr, 'blush')
                cr.fill()
            cr.pop_group_to_source()
            cr.paint_with_alpha(min(1, (p - 0.12) / 0.65))
        cr.restore()
        return False

    def command(self, *_):
        message = self.sock.recv(100).decode()
        if message == 'preview':
            self.preview = True
            self.sync()
            self.pinned = True
            self.animate(1)
        elif message == 'collapse':
            self.pinned = self.hovered = False
            self.animate(0)
        elif message == 'close':
            self.preview = False
            self.pinned = self.hovered = False
            self.animate(0)
            self.sync()
        elif message == 'quit':
            Gtk.main_quit()
        return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', action='store_true', help='Preview the card using the current YouTube media session')
    parser.add_argument('--close', action='store_true', help='End a preview and return to automatic visibility')
    parser.add_argument('--collapse', action='store_true', help='Collapse a preview without ending it')
    parser.add_argument('--quit', action='store_true')
    args = parser.parse_args()
    command = 'preview' if args.preview else 'collapse' if args.collapse else 'close' if args.close else 'quit' if args.quit else None
    if command:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        client.sendto(command.encode(), str(SOCKET))
        return
    lock = (RUNTIME / 'instance.lock').open('w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    island = Island()
    GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (Gtk.main_quit(), False)[1])
    try:
        Gtk.main()
    finally:
        island.sock.close()
        SOCKET.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
