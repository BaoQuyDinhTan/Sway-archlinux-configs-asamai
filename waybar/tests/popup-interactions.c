/* Build with the same pkg-config flags as hover-cards.c; needs a Wayland display. */
#include "../hover-cards.c"
#include <glib/gstdio.h>

static guint native_clicks;
static gboolean native_click(GtkWidget *w, GdkEventButton *event, gpointer data)
{
    (void)w; (void)event; (void)data;
    native_clicks++;
    return TRUE;
}
static void pump(gint milliseconds)
{
    gint64 end = g_get_monotonic_time()+milliseconds*1000;
    while (g_get_monotonic_time()<end) {
        while (g_main_context_iteration(NULL, FALSE)) {}
        g_usleep(1000);
    }
}
static void press(GtkWidget *owner, guint button)
{
    GdkEvent *event = gdk_event_new(GDK_BUTTON_PRESS);
    event->button.window = g_object_ref(gtk_widget_get_window(owner));
    event->button.button = button;
    gtk_widget_event(owner, event);
    gdk_event_free(event);
}
int main(int argc, char **argv)
{
    gchar *home = g_dir_make_tmp("popup-interactions-XXXXXX", NULL);
    g_setenv("HOME", home, TRUE);
    gtk_init(&argc, &argv);
    gtk_module_init(NULL, NULL);
    calendar_card.last_spawn = g_get_monotonic_time();
    GtkWidget *window = gtk_window_new(GTK_WINDOW_TOPLEVEL);
    gtk_widget_set_name(window, "waybar");
    gtk_window_set_accept_focus(GTK_WINDOW(window), FALSE);
    gtk_layer_init_for_window(GTK_WINDOW(window));
    gtk_layer_set_layer(GTK_WINDOW(window), GTK_LAYER_SHELL_LAYER_OVERLAY);
    gtk_layer_set_exclusive_zone(GTK_WINDOW(window), -1);
    gtk_layer_set_anchor(GTK_WINDOW(window), GTK_LAYER_SHELL_EDGE_BOTTOM, TRUE);
    GtkWidget *owner = gtk_event_box_new();
    GtkWidget *label = gtk_label_new("Popup test");
    gtk_widget_set_name(label, "clock");
    gtk_widget_set_has_tooltip(label, TRUE);
    g_signal_connect(owner, "button-press-event", G_CALLBACK(native_click), NULL);
    gtk_container_add(GTK_CONTAINER(owner), label);
    gtk_container_add(GTK_CONTAINER(window), owner);
    gtk_widget_show_all(window);
    pump(100);
    g_assert_true(g_object_get_data(G_OBJECT(owner), "hover-card-source")==label);
    GdkEventCrossing crossing = {0};
    block_enter(owner, &crossing, NULL);
    g_assert_null(card.window);
    press(owner, 3);
    g_assert_cmpuint(native_clicks, ==, 1);
    g_assert_null(card.window);
    press(owner, 1);
    pump(300);
    g_assert_cmpuint(native_clicks, ==, 1);
    g_assert_true(gtk_widget_get_visible(card.window));
    g_assert_cmpfloat(card.target, ==, 1);
    card_leave(owner, &crossing, NULL);
    block_enter(owner, &crossing, NULL);
    pump(300);
    g_assert_true(gtk_widget_get_visible(card.window));
    card_leave(owner, &crossing, NULL);
    pump(550);
    g_assert_false(gtk_widget_get_visible(card.window));
    block_enter(owner, &crossing, NULL);
    pump(100);
    g_assert_false(gtk_widget_get_visible(card.window));
    /* Power's left-click must reach the native selector command. */
    gtk_widget_set_name(label, "custom-power");
    press(owner, 1);
    g_assert_cmpuint(native_clicks, ==, 2);
    g_assert_false(gtk_widget_get_visible(card.window));
    gtk_widget_destroy(window);
    g_rmdir(home); g_free(home);
    g_print("Passed: GTK hooks, click-open cards, right-click preserved, leave closes, hover stays closed, power selector receives left-click.\n");
    return 0;
}
