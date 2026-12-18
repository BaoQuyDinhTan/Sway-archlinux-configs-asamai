#!/usr/bin/python3
"""A brief, pointer-transparent wallpaper crossfade on each monitor."""
import argparse
import subprocess
import time

import cairo
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
gi.require_version('GtkLayerShell', '0.1')
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, GtkLayerShell


def paint(cr, image, width, height, alpha=1):
    scale = max(width / image.get_width(), height / image.get_height())
    cr.save()
    cr.translate((width - image.get_width() * scale) / 2, (height - image.get_height() * scale) / 2)
    cr.scale(scale, scale)
    Gdk.cairo_set_source_pixbuf(cr, image, 0, 0)
    cr.paint_with_alpha(alpha)
    cr.restore()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old')
    parser.add_argument('new')
    args = parser.parse_args()
    old = GdkPixbuf.Pixbuf.new_from_file(args.old)
    new = GdkPixbuf.Pixbuf.new_from_file(args.new)
    display = Gdk.Display.get_default()
    windows = []
    started = [None]

    def draw(canvas, cr):
        progress = 0 if started[0] is None else min(1, (time.monotonic() - started[0]) / .55)
        eased = progress * progress * (3 - 2 * progress)
        paint(cr, old, canvas.get_allocated_width(), canvas.get_allocated_height())
        paint(cr, new, canvas.get_allocated_width(), canvas.get_allocated_height(), eased)
        return False

    for index in range(display.get_n_monitors()):
        window = Gtk.Window()
        window.set_name('sakura-wallpaper-fade')
        window.set_decorated(False)
        window.set_accept_focus(False)
        GtkLayerShell.init_for_window(window)
        GtkLayerShell.set_monitor(window, display.get_monitor(index))
        GtkLayerShell.set_namespace(window, 'sakura-wallpaper-fade')
        GtkLayerShell.set_layer(window, GtkLayerShell.Layer.BOTTOM)
        GtkLayerShell.set_keyboard_mode(window, GtkLayerShell.KeyboardMode.NONE)
        GtkLayerShell.set_exclusive_zone(window, -1)
        for edge in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
            GtkLayerShell.set_anchor(window, edge, True)
        canvas = Gtk.DrawingArea()
        canvas.connect('draw', draw)
        window.add(canvas)
        window.connect('realize', lambda widget: widget.get_window().input_shape_combine_region(cairo.Region(), 0, 0))
        window.show_all()
        windows.append((window, canvas))

    def begin():
        result = subprocess.run(['swaymsg', f'output * bg "{args.new}" fill'], capture_output=True, timeout=5)
        if result.returncode:
            Gtk.main_quit()
            return False
        started[0] = time.monotonic()
        print('READY', flush=True)

        def frame():
            for _, canvas in windows:
                canvas.queue_draw()
            if time.monotonic() - started[0] > .65:
                Gtk.main_quit()
                return False
            return True
        GLib.timeout_add(16, frame)
        return False

    # Give the old image a frame before replacing the actual background.
    GLib.timeout_add(80, begin)
    Gtk.main()
    for window, _ in windows:
        window.destroy()


if __name__ == '__main__':
    main()
