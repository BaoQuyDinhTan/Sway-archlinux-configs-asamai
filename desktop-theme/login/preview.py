#!/usr/bin/python3
"""Render a local visual preview; this does not authenticate or lock anything."""
from pathlib import Path
import time
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, GdkPixbuf

BASE = Path(__file__).resolve().parent
Gtk.init([])
provider = Gtk.CssProvider()
provider.load_from_path(str(BASE / 'Sky-Login/gtk-3.0/gtk.css'))
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
window = Gtk.OffscreenWindow()
window.set_default_size(1280, 800)
overlay = Gtk.Overlay()
background = Gtk.DrawingArea()
background.set_size_request(1280, 800)
photo = GdkPixbuf.Pixbuf.new_from_file(str(BASE / 'blue-alpine-lake.jpg'))


def draw(_widget, cr):
    scale = max(1280 / photo.get_width(), 800 / photo.get_height())
    cr.translate((1280 - photo.get_width() * scale) / 2, (800 - photo.get_height() * scale) / 2)
    cr.scale(scale, scale)
    Gdk.cairo_set_source_pixbuf(cr, photo, 0, 0)
    cr.paint()
    return False


background.connect('draw', draw)
overlay.add(background)
panel = Gtk.EventBox()
panel.set_name('panel_window')
panel.set_valign(Gtk.Align.START)
panel.set_halign(Gtk.Align.FILL)
bar = Gtk.Box(spacing=18)
bar.set_border_width(10)
clock = Gtk.Label(label='Tue 27 Oct  13:00')
clock.set_hexpand(True)
bar.pack_start(clock, True, True, 0)
bar.pack_start(Gtk.Label(label='EN  |  Sway  |  Power'), False, False, 0)
panel.add(bar)
overlay.add_overlay(panel)
card = Gtk.EventBox()
card.set_name('login_window')
card.set_halign(Gtk.Align.CENTER)
card.set_valign(Gtk.Align.CENTER)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
box.set_border_width(24)
box.set_size_request(330, -1)
user = Gtk.Label(label='asamai', xalign=0)
user.set_name('user_label')
box.pack_start(user, False, False, 0)
prompt = Gtk.Entry()
prompt.set_placeholder_text('Password')
prompt.set_visibility(False)
prompt.set_name('prompt_entry')
box.pack_start(prompt, False, False, 0)
button = Gtk.Button(label='Log In')
button.set_name('login_button')
box.pack_start(button, False, False, 0)
card.add(box)
overlay.add_overlay(card)
window.add(overlay)
window.show_all()
prompt.grab_focus()
for _ in range(30):
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)
    time.sleep(.01)
pixbuf = window.get_pixbuf()
if pixbuf is None:
    raise RuntimeError('Preview rendering failed')
pixbuf.savev(str(BASE / 'preview.png'), 'png', [], [])
window.destroy()
print(BASE / 'preview.png')
