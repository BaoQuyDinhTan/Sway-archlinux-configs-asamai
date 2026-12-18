/* Click-open detail cards for Waybar. Native module callbacks provide
 * the content; this module owns only hover handling and presentation. */
#include <gtk/gtk.h>
#include <gtk-layer-shell.h>
#include <gmodule.h>
#include <math.h>
#include <string.h>

typedef struct {
    GtkWidget *window, *canvas, *source;
    PangoLayout *layout;
    GdkRGBA surface, outline, text;
    gint width, height, compact_width, center;
    gdouble progress, start, target;
    gint64 started;
    guint tick, close_timer, refresh_timer;
    gboolean is_calendar;
} Card;

static Card card;
static gboolean capturing;
static GtkTooltip *probe;
static GtkWidget *probe_window;
static void animate(gdouble target);
static void rounded(cairo_t *cr, gdouble x, gdouble y, gdouble w, gdouble h, gdouble r);
#include "calendar-card.h"

static void cancel_close(void)
{
    if (card.close_timer) {
        g_source_remove(card.close_timer);
        card.close_timer = 0;
    }
}

static gboolean close_card(gpointer data)
{
    (void)data;
    card.close_timer = 0;
    animate(0);
    return G_SOURCE_REMOVE;
}

static gboolean card_enter(GtkWidget *widget, GdkEventCrossing *event, gpointer data)
{
    (void)widget; (void)event; (void)data;
    cancel_close();
    animate(1);
    return FALSE;
}

static gboolean card_leave(GtkWidget *widget, GdkEventCrossing *event, gpointer data)
{
    (void)widget; (void)data;
    if (event->detail == GDK_NOTIFY_INFERIOR)
        return FALSE;
    cancel_close();
    card.close_timer = g_timeout_add(180, close_card, NULL);
    return FALSE;
}

static void rounded(cairo_t *cr, gdouble x, gdouble y, gdouble w, gdouble h, gdouble r)
{
    (void)r;
    r = 0; /* Square geometry shared by the bar and its popups. */
    cairo_new_sub_path(cr);
    cairo_arc(cr, x+w-r, y+r, r, -G_PI/2, 0);
    cairo_arc(cr, x+w-r, y+h-r, r, 0, G_PI/2);
    cairo_arc(cr, x+r, y+h-r, r, G_PI/2, G_PI);
    cairo_arc(cr, x+r, y+r, r, G_PI, G_PI*1.5);
    cairo_close_path(cr);
}

static gboolean draw_card(GtkWidget *widget, cairo_t *cr, gpointer data)
{
    (void)data;
    cairo_set_operator(cr, CAIRO_OPERATOR_SOURCE);
    cairo_set_source_rgba(cr, 0, 0, 0, 0);
    cairo_paint(cr);
    cairo_set_operator(cr, CAIRO_OPERATOR_OVER);
    gdouble p = card.progress;
    gdouble w = card.compact_width + (card.width-card.compact_width)*p;
    gdouble h = 24 + (card.height-24)*p;
    gdouble x = CLAMP(card.center-w/2, 0, card.width-w);
    rounded(cr, x+0.5, 0.5, w-1, h-1, 12+9*p);
    gdk_cairo_set_source_rgba(cr, &card.surface);
    cairo_fill_preserve(cr);
    GdkRGBA edge = card.outline;
    edge.alpha = 0.70;
    gdk_cairo_set_source_rgba(cr, &edge);
    cairo_set_line_width(cr, 1);
    cairo_stroke_preserve(cr);
    cairo_clip(cr);
    GdkRGBA ink = card.text;
    ink.alpha = CLAMP((p-0.20)/0.80, 0, 1);
    gdk_cairo_set_source_rgba(cr, &ink);
    /* Keep all content inside the growing card instead of cutting letters off. */
    gdouble scale = MIN(w/card.width, h/card.height);
    cairo_save(cr);
    cairo_translate(cr, x, 0);
    cairo_scale(cr, scale, scale);
    if (card.is_calendar) {
        cairo_push_group(cr);
        calendar_draw(cr);
        cairo_pop_group_to_source(cr);
        cairo_paint_with_alpha(cr, ink.alpha);
    } else {
        cairo_move_to(cr, 24, 18);
        pango_cairo_show_layout(cr, card.layout);
    }
    cairo_restore(cr);

    /* Transparent parts of the animation must not intercept other blocks. */
    cairo_rectangle_int_t rect = {(int)x, 0, (int)ceil(w), (int)ceil(h)};
    cairo_region_t *region = cairo_region_create_rectangle(&rect);
    GdkWindow *window = gtk_widget_get_window(widget);
    if (window)
        gdk_window_input_shape_combine_region(window, region, 0, 0);
    cairo_region_destroy(region);
    return FALSE;
}

static gboolean frame(GtkWidget *widget, GdkFrameClock *clock, gpointer data)
{
    (void)clock; (void)data;
    gdouble t = MIN(1.0, (g_get_monotonic_time()-card.started)/240000.0);
    gdouble ease = 1-pow(1-t, 3);
    card.progress = card.start+(card.target-card.start)*ease;
    gtk_widget_queue_draw(card.canvas);
    if (t < 1)
        return G_SOURCE_CONTINUE;
    card.tick = 0;
    if (card.target == 0) {
        gtk_widget_hide(widget);
        g_clear_object(&card.source);
    }
    return G_SOURCE_REMOVE;
}

static void animate(gdouble target)
{
    if (!card.window || !gtk_widget_get_visible(card.window))
        return;
    if (card.target == target && (card.tick || card.progress == target))
        return;
    card.start = card.progress;
    card.target = target;
    card.started = g_get_monotonic_time();
    if (!card.tick)
        card.tick = gtk_widget_add_tick_callback(card.window, frame, NULL, NULL);
}

static void collect_labels(GtkWidget *widget, gpointer data)
{
    GString *markup = data;
    if (!gtk_widget_get_visible(widget))
        return;
    if (GTK_IS_LABEL(widget)) {
        const gchar *label = gtk_label_get_label(GTK_LABEL(widget));
        if (label && *label) {
            if (markup->len)
                g_string_append_c(markup, '\n');
            if (gtk_label_get_use_markup(GTK_LABEL(widget)))
                g_string_append(markup, label);
            else {
                gchar *escaped = g_markup_escape_text(label, -1);
                g_string_append(markup, escaped);
                g_free(escaped);
            }
        }
    } else if (GTK_IS_CONTAINER(widget)) {
        gtk_container_foreach(GTK_CONTAINER(widget), collect_labels, data);
    }
}

static gchar *get_details(GtkWidget *source)
{
    if (!probe) {
        GList *before = gtk_window_list_toplevels();
        probe = g_object_new(GTK_TYPE_TOOLTIP, NULL);
        GList *after = gtk_window_list_toplevels();
        for (GList *it=after; it; it=it->next) {
            if (!g_list_find(before, it->data) &&
                !g_strcmp0(G_OBJECT_TYPE_NAME(it->data), "GtkTooltipWindow")) {
                probe_window = it->data;
                break;
            }
        }
        g_list_free(before);
        g_list_free(after);
    }
    if (!probe_window)
        return NULL;
    gtk_tooltip_set_custom(probe, NULL);
    gtk_tooltip_set_markup(probe, NULL);
    gtk_tooltip_set_icon(probe, NULL);
    gboolean handled = FALSE;
    capturing = TRUE;
    gtk_widget_set_has_tooltip(source, TRUE);
    g_signal_emit_by_name(source, "query-tooltip", 0, 0, FALSE, probe, &handled);
    gtk_widget_set_has_tooltip(source, FALSE);
    capturing = FALSE;
    GString *markup = g_string_new(NULL);
    if (handled) {
        GtkWidget *child = gtk_bin_get_child(GTK_BIN(probe_window));
        if (child)
            collect_labels(child, markup);
    }
    /* Return the calendar's live label to its module after taking a snapshot. */
    gtk_tooltip_set_custom(probe, NULL);
    return g_string_free(markup, FALSE);
}

static void create_window(void)
{
    card.window = gtk_window_new(GTK_WINDOW_TOPLEVEL);
    gtk_widget_set_name(card.window, "waybar-hover-card");
    gtk_widget_set_app_paintable(card.window, TRUE);
    gtk_window_set_decorated(GTK_WINDOW(card.window), FALSE);
    gtk_window_set_accept_focus(GTK_WINDOW(card.window), FALSE);
    GdkScreen *screen = gtk_widget_get_screen(card.window);
    GdkVisual *visual = gdk_screen_get_rgba_visual(screen);
    if (visual)
        gtk_widget_set_visual(card.window, visual);
    gtk_layer_init_for_window(GTK_WINDOW(card.window));
    gtk_layer_set_namespace(GTK_WINDOW(card.window), "waybar-hover-card");
    gtk_layer_set_layer(GTK_WINDOW(card.window), GTK_LAYER_SHELL_LAYER_OVERLAY);
    gtk_layer_set_anchor(GTK_WINDOW(card.window), GTK_LAYER_SHELL_EDGE_TOP, TRUE);
    gtk_layer_set_anchor(GTK_WINDOW(card.window), GTK_LAYER_SHELL_EDGE_LEFT, TRUE);
    gtk_layer_set_exclusive_zone(GTK_WINDOW(card.window), -1);
    gtk_layer_set_keyboard_mode(GTK_WINDOW(card.window), GTK_LAYER_SHELL_KEYBOARD_MODE_NONE);
    GtkCssProvider *css = gtk_css_provider_new();
    gtk_css_provider_load_from_data(css,
        "window#waybar-hover-card { background: transparent; background-image: none; border: none; box-shadow: none; padding: 0; margin: 0; }", -1, NULL);
    gtk_style_context_add_provider(gtk_widget_get_style_context(card.window),
        GTK_STYLE_PROVIDER(css), GTK_STYLE_PROVIDER_PRIORITY_USER+1);
    g_object_unref(css);
    card.canvas = gtk_drawing_area_new();
    gtk_widget_add_events(card.canvas, GDK_ENTER_NOTIFY_MASK|GDK_LEAVE_NOTIFY_MASK|
        GDK_BUTTON_PRESS_MASK|GDK_POINTER_MOTION_MASK|GDK_SCROLL_MASK|GDK_SMOOTH_SCROLL_MASK);
    g_signal_connect(card.canvas, "draw", G_CALLBACK(draw_card), NULL);
    g_signal_connect(card.canvas, "enter-notify-event", G_CALLBACK(card_enter), NULL);
    g_signal_connect(card.canvas, "leave-notify-event", G_CALLBACK(card_leave), NULL);
    g_signal_connect(card.canvas, "motion-notify-event", G_CALLBACK(calendar_motion), NULL);
    g_signal_connect(card.canvas, "button-press-event", G_CALLBACK(calendar_click), NULL);
    g_signal_connect(card.canvas, "scroll-event", G_CALLBACK(calendar_scroll), NULL);
    gtk_container_add(GTK_CONTAINER(card.window), card.canvas);
    card.layout = gtk_widget_create_pango_layout(card.canvas, NULL);
    PangoFontDescription *font = pango_font_description_from_string("JetBrainsMono Nerd Font Mono Medium");
    pango_font_description_set_absolute_size(font, 13*PANGO_SCALE);
    pango_layout_set_font_description(card.layout, font);
    pango_font_description_free(font);
    pango_layout_set_wrap(card.layout, PANGO_WRAP_WORD_CHAR);
}

static void palette(GtkWidget *source)
{
    GtkStyleContext *style = gtk_widget_get_style_context(source);
    if (!gtk_style_context_lookup_color(style, "surface", &card.surface))
        gdk_rgba_parse(&card.surface, "#000000");
    if (!gtk_style_context_lookup_color(style, "lavender", &card.outline))
        gdk_rgba_parse(&card.outline, "#b7b7e2");
    if (!gtk_style_context_lookup_color(style, "text", &card.text))
        gdk_rgba_parse(&card.text, "#e5e8f4");
}

static gboolean refresh_card(gpointer data)
{
    (void)data;
    if (card.source && gtk_widget_get_visible(card.window)) {
        if (!gtk_widget_get_mapped(card.source)) {
            animate(0);
            return G_SOURCE_CONTINUE;
        }
        if (card.is_calendar) {
            calendar_init();
        } else {
            gchar *details = get_details(card.source);
            if (details && *details)
                pango_layout_set_markup(card.layout, details, -1);
            g_free(details);
        }
        gtk_widget_queue_draw(card.canvas);
    }
    return G_SOURCE_CONTINUE;
}

static gboolean block_enter(GtkWidget *owner, GdkEventCrossing *event, gpointer data)
{
    (void)event; (void)data;
    GtkWidget *source = g_object_get_data(G_OBJECT(owner), "hover-card-source");
    /* Hover can keep an already opened card alive, but never opens one. */
    if (source && card.source == source && card.window &&
        gtk_widget_get_visible(card.window) && card.target > 0)
        cancel_close();
    return FALSE;
}

static gboolean block_click(GtkWidget *owner, GdkEventButton *event, gpointer data)
{
    (void)data;
    if (event->button != 1)
        return FALSE;
    GtkWidget *source = g_object_get_data(G_OBJECT(owner), "hover-card-source");
    if (!source)
        return FALSE;
    /* Let Waybar run the power selector configured on left-click. */
    if (!g_strcmp0(gtk_widget_get_name(source), "custom-power"))
        return FALSE;
    gboolean is_calendar = !g_strcmp0(gtk_widget_get_name(source), "clock");
    gchar *details = is_calendar ? g_strdup("") : get_details(source);
    if (!is_calendar && (!details || !*details)) {
        g_free(details);
        return FALSE;
    }
    cancel_close();
    if (!card.window)
        create_window();
    if (card.source == source && gtk_widget_get_visible(card.window)) {
        animate(card.target > 0 ? 0 : 1);
        g_free(details);
        return TRUE;
    }
    if (card.tick) {
        gtk_widget_remove_tick_callback(card.window, card.tick);
        card.tick = 0;
    }
    gtk_widget_hide(card.window);
    g_set_object(&card.source, source);
    card.is_calendar = is_calendar;
    if (is_calendar)
        calendar_open();
    palette(source);
    GtkWidget *bar = gtk_widget_get_toplevel(owner);
    GdkMonitor *monitor = gtk_layer_get_monitor(GTK_WINDOW(bar));
    if (!monitor)
        monitor = gdk_display_get_monitor_at_window(gtk_widget_get_display(bar), gtk_widget_get_window(bar));
    GdkRectangle geometry;
    gdk_monitor_get_geometry(monitor, &geometry);
    gtk_layer_set_monitor(GTK_WINDOW(card.window), monitor);
    pango_layout_set_width(card.layout, -1);
    pango_layout_set_markup(card.layout, details, -1);
    g_free(details);
    gint text_width, text_height;
    pango_layout_get_pixel_size(card.layout, &text_width, &text_height);
    gint max_width = MIN(520, geometry.width-56);
    if (text_width > max_width) {
        pango_layout_set_width(card.layout, max_width*PANGO_SCALE);
        pango_layout_get_pixel_size(card.layout, &text_width, &text_height);
    }
    card.width = text_width+48;
    card.height = MIN(text_height+36, geometry.height-40);
    if (is_calendar) {
        card.width = CAL_WIDTH;
        card.height = CAL_HEIGHT;
    }
    card.compact_width = MIN(card.width, MAX(24, gtk_widget_get_allocated_width(owner)));
    gint x=0, y=0;
    gtk_widget_translate_coordinates(owner, bar, 0, 0, &x, &y);
    x += gtk_layer_get_margin(GTK_WINDOW(bar), GTK_LAYER_SHELL_EDGE_LEFT);
    gint center = x+gtk_widget_get_allocated_width(owner)/2;
    gint left = CLAMP(center-card.width/2, 6, MAX(6, geometry.width-card.width-6));
    card.center = center-left;
    gtk_layer_set_margin(GTK_WINDOW(card.window), GTK_LAYER_SHELL_EDGE_LEFT, left);
    gtk_layer_set_margin(GTK_WINDOW(card.window), GTK_LAYER_SHELL_EDGE_TOP,
        gtk_widget_get_allocated_height(bar)+4);
    gtk_widget_set_size_request(card.canvas, card.width, card.height);
    gtk_window_resize(GTK_WINDOW(card.window), card.width, card.height);
    card.progress = card.start = card.target = 0;
    gtk_widget_show_all(card.window);
    animate(1);
    if (!card.refresh_timer)
        card.refresh_timer = g_timeout_add_seconds(1, refresh_card, NULL);
    return TRUE;
}

/* The generic event signal runs before Waybar's button handler, which consumes
 * presses even when no on-click command is configured. Preserve right-click
 * and scroll events for the module's own actions. */
static gboolean block_event(GtkWidget *owner, GdkEvent *event, gpointer data)
{
    if (event->type == GDK_BUTTON_PRESS && event->button.button == 1)
        return block_click(owner, &event->button, data);
    return FALSE;
}

static void register_source(GtkWidget *source)
{
    if (capturing || !gtk_widget_get_has_tooltip(source))
        return;
    const gchar *name = gtk_widget_get_name(source);
    if (g_strcmp0(name, "clock") && g_strcmp0(name, "pulseaudio") &&
        g_strcmp0(name, "network") && g_strcmp0(name, "battery") &&
        g_strcmp0(name, "custom-power"))
        return;
    GtkWidget *owner = source;
    while (owner && !GTK_IS_EVENT_BOX(owner))
        owner = gtk_widget_get_parent(owner);
    if (!owner)
        return;
    if (!g_object_get_data(G_OBJECT(owner), "hover-card-source")) {
        g_object_set_data(G_OBJECT(owner), "hover-card-source", source);
        gtk_widget_add_events(owner, GDK_ENTER_NOTIFY_MASK|GDK_LEAVE_NOTIFY_MASK|GDK_BUTTON_PRESS_MASK);
        g_signal_connect(owner, "event", G_CALLBACK(block_event), NULL);
        g_signal_connect(owner, "enter-notify-event", G_CALLBACK(block_enter), NULL);
        g_signal_connect(owner, "leave-notify-event", G_CALLBACK(card_leave), NULL);
    }
    gtk_widget_set_has_tooltip(source, FALSE);
}

static void tooltip_changed(GObject *object, GParamSpec *spec, gpointer data)
{
    (void)spec; (void)data;
    register_source(GTK_WIDGET(object));
}

static gboolean on_realize(GSignalInvocationHint *hint, guint count,
                           const GValue *values, gpointer data)
{
    (void)hint; (void)count; (void)data;
    GtkWidget *widget = g_value_get_object(values);
    GtkWidget *top = gtk_widget_get_toplevel(widget);
    if (!GTK_IS_WINDOW(top) || g_strcmp0(gtk_widget_get_name(top), "waybar") ||
        g_object_get_data(G_OBJECT(widget), "hover-card-watched"))
        return TRUE;
    g_object_set_data(G_OBJECT(widget), "hover-card-watched", GINT_TO_POINTER(1));
    g_signal_connect(widget, "notify::has-tooltip", G_CALLBACK(tooltip_changed), NULL);
    register_source(widget);
    return TRUE;
}

G_MODULE_EXPORT void gtk_module_init(gint *argc, gchar ***argv)
{
    (void)argc; (void)argv;
    /* GTK loads modules before GtkWidget's class necessarily exists. Register
     * its signals before looking up realize, otherwise the hook gets ID 0. */
    gpointer widget_class = g_type_class_ref(GTK_TYPE_WIDGET);
    g_signal_add_emission_hook(g_signal_lookup("realize", GTK_TYPE_WIDGET),
                               0, on_realize, NULL, NULL);
    g_type_class_unref(widget_class);
    g_timeout_add_seconds(300, calendar_background, NULL);
}
