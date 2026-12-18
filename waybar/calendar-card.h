/* Interactive calendar presentation; included by hover-cards.c. */
#include <json-glib/json-glib.h>
#include <sys/stat.h>

#define CAL_WIDTH 432
#define CAL_HEIGHT 626
#define CAL_GRID_Y 116
#define CAL_CELL_W 54
#define CAL_CELL_H 40

typedef struct {
    GDate today, selected, grid_start;
    gint year, month, offset, hover_day, hover_action;
    guint marks[42];
    JsonParser *parser;
    JsonObject *snapshot;
    JsonArray *events;
    GPtrArray *agenda;
    PangoLayout *text_layout;
    gint64 file_mtime;
    goffset file_size;
    gint64 last_spawn;
} CalendarCard;
static CalendarCard calendar_card;

static gchar *calendar_path(const gchar *suffix)
{
    return g_build_filename(g_get_home_dir(), suffix, NULL);
}

static const gchar *calendar_string(JsonObject *object, const gchar *key)
{
    if (!object || !json_object_has_member(object, key))
        return "";
    JsonNode *node = json_object_get_member(object, key);
    return JSON_NODE_HOLDS_VALUE(node) && json_node_get_value_type(node) == G_TYPE_STRING
        ? json_node_get_string(node) : "";
}

static void calendar_iso(const GDate *date, gchar result[11])
{
    g_snprintf(result, 11, "%04u-%02u-%02u", g_date_get_year(date),
        g_date_get_month(date), g_date_get_day(date));
}

static void calendar_index(void)
{
    CalendarCard *c = &calendar_card;
    if (!c->agenda)
        c->agenda = g_ptr_array_new();
    g_ptr_array_set_size(c->agenda, 0);
    memset(c->marks, 0, sizeof(c->marks));
    g_date_clear(&c->grid_start, 1);
    g_date_set_dmy(&c->grid_start, 1, c->month, c->year);
    g_date_subtract_days(&c->grid_start, g_date_get_weekday(&c->grid_start)-1);
    gchar selected[11];
    calendar_iso(&c->selected, selected);
    if (!c->events)
        return;
    for (guint i=0; i<json_array_get_length(c->events); i++) {
        JsonNode *node = json_array_get_element(c->events, i);
        if (!JSON_NODE_HOLDS_OBJECT(node))
            continue;
        JsonObject *event = json_node_get_object(node);
        const gchar *start = calendar_string(event, "start_date");
        const gchar *end = calendar_string(event, "end_date");
        if (!*start || !*end)
            continue;
        if (strcmp(selected, start)>=0 && strcmp(selected, end)<=0)
            g_ptr_array_add(c->agenda, event);
        GDate day = c->grid_start;
        for (gint cell=0; cell<42; cell++, g_date_add_days(&day, 1)) {
            gchar key[11];
            calendar_iso(&day, key);
            if (strcmp(key, start)>=0 && strcmp(key, end)<=0)
                c->marks[cell]++;
        }
    }
    c->offset = MIN(c->offset, MAX(0, (gint)c->agenda->len-2));
}

static void calendar_reload(void)
{
    CalendarCard *c = &calendar_card;
    gchar *path = calendar_path(".cache/waybar-calendar/agenda.json");
    struct stat info;
    if (stat(path, &info)) {
        g_free(path);
        return;
    }
    gint64 modified = (gint64)info.st_mtim.tv_sec*G_GINT64_CONSTANT(1000000000)+info.st_mtim.tv_nsec;
    if (c->parser && modified == c->file_mtime && info.st_size == c->file_size) {
        g_free(path);
        return;
    }
    JsonParser *parser = json_parser_new();
    if (json_parser_load_from_file(parser, path, NULL) &&
        JSON_NODE_HOLDS_OBJECT(json_parser_get_root(parser))) {
        JsonObject *snapshot = json_node_get_object(json_parser_get_root(parser));
        c->snapshot = snapshot;
        c->events = json_object_has_member(snapshot, "events")
            && JSON_NODE_HOLDS_ARRAY(json_object_get_member(snapshot, "events"))
            ? json_object_get_array_member(snapshot, "events") : NULL;
        g_clear_object(&c->parser);
        c->parser = parser;
        c->file_mtime = modified;
        c->file_size = info.st_size;
        calendar_index();
    } else {
        g_object_unref(parser);
    }
    g_free(path);
}

static void calendar_spawn(const gchar *argument)
{
    gchar *script = calendar_path(".config/waybar/calendar-sync.py");
    gchar *argv[] = {"/usr/bin/python3", script, (gchar *)argument, NULL};
    /* Waybar's GTK_MODULES hook must not be injected into the setup dialog. */
    gchar **environment = g_get_environ();
    environment = g_environ_unsetenv(environment, "GTK_MODULES");
    g_spawn_async(NULL, argv, environment, 0, NULL, NULL, NULL, NULL);
    g_strfreev(environment);
    g_free(script);
}

static void calendar_sync(gboolean force)
{
    gint64 now = g_get_monotonic_time();
    if (force || now-calendar_card.last_spawn > 300*G_USEC_PER_SEC) {
        calendar_card.last_spawn = now;
        calendar_spawn(force ? "--force" : "--sync");
    }
}

static gboolean calendar_background(gpointer data)
{
    (void)data;
    calendar_sync(FALSE);
    return G_SOURCE_CONTINUE;
}

static void calendar_select_today(void)
{
    CalendarCard *c = &calendar_card;
    c->selected = c->today;
    c->year = g_date_get_year(&c->today);
    c->month = g_date_get_month(&c->today);
    c->offset = 0;
    c->hover_day = -1;
    c->hover_action = 0;
    calendar_index();
}

static void calendar_init(void)
{
    CalendarCard *c = &calendar_card;
    GDateTime *now = g_date_time_new_now_local();
    g_date_clear(&c->today, 1);
    g_date_set_dmy(&c->today, g_date_time_get_day_of_month(now),
        g_date_time_get_month(now), g_date_time_get_year(now));
    g_date_time_unref(now);
    if (!g_date_valid(&c->selected))
        calendar_select_today();
    calendar_reload();
    calendar_sync(FALSE);
}

static void calendar_open(void)
{
    calendar_init();
    calendar_select_today();
}

static void calendar_text(cairo_t *cr, const gchar *text, gdouble x, gdouble y,
                          gint width, gdouble size, const gchar *color,
                          gboolean bold, gboolean centered)
{
    CalendarCard *c = &calendar_card;
    if (!c->text_layout)
        c->text_layout = gtk_widget_create_pango_layout(card.canvas, NULL);
    PangoFontDescription *font = pango_font_description_from_string("JetBrainsMono Nerd Font Mono");
    pango_font_description_set_absolute_size(font, size*PANGO_SCALE);
    pango_font_description_set_weight(font, bold ? PANGO_WEIGHT_BOLD : PANGO_WEIGHT_MEDIUM);
    pango_layout_set_font_description(c->text_layout, font);
    pango_font_description_free(font);
    pango_layout_set_text(c->text_layout, text, -1);
    pango_layout_set_width(c->text_layout, width*PANGO_SCALE);
    pango_layout_set_ellipsize(c->text_layout, PANGO_ELLIPSIZE_END);
    pango_layout_set_single_paragraph_mode(c->text_layout, TRUE);
    pango_layout_set_alignment(c->text_layout, centered ? PANGO_ALIGN_CENTER : PANGO_ALIGN_LEFT);
    GdkRGBA ink;
    gdk_rgba_parse(&ink, color);
    gdk_cairo_set_source_rgba(cr, &ink);
    cairo_move_to(cr, x, y);
    pango_cairo_show_layout(cr, c->text_layout);
}

static void calendar_box(cairo_t *cr, gint x, gint y, gint w, gint h,
                         gint radius, const gchar *color)
{
    GdkRGBA ink;
    gdk_rgba_parse(&ink, color);
    gdk_cairo_set_source_rgba(cr, &ink);
    rounded(cr, x, y, w, h, radius);
    cairo_fill(cr);
}

static void calendar_draw(cairo_t *cr)
{
    CalendarCard *c = &calendar_card;
    gchar title[96], subtitle[96];
    GDate first;
    g_date_clear(&first, 1);
    g_date_set_dmy(&first, 1, c->month, c->year);
    g_date_strftime(title, sizeof(title), "%B %Y", &first);
    g_date_strftime(subtitle, sizeof(subtitle), "%A, %e %B", &c->today);
    calendar_text(cr, title, 24, 22, 276, 20, "#fff7fb", TRUE, FALSE);
    calendar_text(cr, subtitle, 24, 56, 280, 12, "#c9b7c1", FALSE, FALSE);
    for (gint i=0; i<2; i++) {
        gint x=316+i*46;
        calendar_box(cr, x, 26, 36, 36, 12, c->hover_action==i+1 ? "#34202b" : "#100b0e");
        calendar_text(cr, i ? "›" : "‹", x, 25, 36, 27, "#f2b8d2", FALSE, TRUE);
    }
    const gchar *weekdays[] = {"M", "T", "W", "T", "F", "S", "S"};
    for (gint i=0; i<7; i++)
        calendar_text(cr, weekdays[i], 27+i*CAL_CELL_W, 92, CAL_CELL_W,
            11, i>4 ? "#f2b8d2" : "#c9b7c1", TRUE, TRUE);
    GDate day = c->grid_start;
    for (gint i=0; i<42; i++, g_date_add_days(&day, 1)) {
        gint col=i%7, row=i/7;
        gint x=27+col*CAL_CELL_W, y=CAL_GRID_Y+row*CAL_CELL_H;
        gboolean selected = g_date_compare(&day, &c->selected)==0;
        gboolean today = g_date_compare(&day, &c->today)==0;
        gboolean outside = (gint)g_date_get_month(&day)!=c->month;
        if (selected)
            calendar_box(cr, x+8, y+1, 38, 35, 12, today ? "#f2b8d2" : "#f2b8d2");
        else if (c->hover_day==i)
            calendar_box(cr, x+8, y+1, 38, 35, 12, "#24151d");
        if (today && !selected) {
            rounded(cr, x+8.5, y+1.5, 37, 34, 12);
            cairo_set_source_rgb(cr, .95, .72, .82);
            cairo_set_line_width(cr, 1);
            cairo_stroke(cr);
        }
        gchar number[4];
        g_snprintf(number, sizeof(number), "%u", g_date_get_day(&day));
        const gchar *ink = selected ? "#000000" : outside ? "#8a707e" : today ? "#f2b8d2" : "#fff7fb";
        calendar_text(cr, number, x, y+7, CAL_CELL_W, 13, ink, selected || today, TRUE);
        if (c->marks[i]) {
            GdkRGBA dot;
            gdk_rgba_parse(&dot, selected ? "#000000" : "#f2b8d2");
            gdk_cairo_set_source_rgba(cr, &dot);
            cairo_arc(cr, x+CAL_CELL_W/2, y+31, 1.6, 0, 2*G_PI);
            cairo_fill(cr);
        }
    }
    cairo_set_source_rgba(cr, .95, .72, .82, .25);
    cairo_move_to(cr, 24, 372.5);
    cairo_line_to(cr, CAL_WIDTH-24, 372.5);
    cairo_stroke(cr);
    g_date_strftime(title, sizeof(title), "%A, %e %b", &c->selected);
    calendar_text(cr, title, 24, 392, 300, 15, "#fff7fb", TRUE, FALSE);
    if (g_date_compare(&c->today, &c->selected)==0) {
        calendar_box(cr, 348, 390, 60, 24, 8, "#24151d");
        calendar_text(cr, "TODAY", 348, 395, 60, 9, "#f2b8d2", TRUE, TRUE);
    }
    const gchar *state = calendar_string(c->snapshot, "status");
    gboolean connected = !strcmp(state, "ready") || !strcmp(state, "offline");
    gchar status[200];
    const gchar *state_color = "#c9b7c1";
    if (!connected) {
        g_strlcpy(status, "GOOGLE CALENDAR · NOT CONNECTED", sizeof(status));
    } else if (!strcmp(state, "offline")) {
        g_strlcpy(status, "OFFLINE · SAVED AGENDA", sizeof(status));
        state_color = "#ffffff";
    } else {
        gint64 stamp = json_object_has_member(c->snapshot, "last_sync")
            ? (gint64)json_object_get_double_member(c->snapshot, "last_sync") : 0;
        GDateTime *sync_time = g_date_time_new_from_unix_local(stamp);
        gchar *clock = sync_time ? g_date_time_format(sync_time, "%H:%M") : g_strdup("");
        g_snprintf(status, sizeof(status), "SYNCED %s · %u EVENT%s", clock,
            c->agenda ? c->agenda->len : 0, c->agenda && c->agenda->len==1 ? "" : "S");
        g_free(clock);
        if (sync_time) g_date_time_unref(sync_time);
        state_color = "#f2b8d2";
    }
    calendar_text(cr, status, 24, 419, 306, 9, state_color, TRUE, FALSE);
    if (connected)
        calendar_text(cr, "Manage", 344, 417, 64, 11, c->hover_action==5 ? "#fff7fb" : "#f2b8d2", FALSE, TRUE);
    gchar selected_iso[11];
    calendar_iso(&c->selected, selected_iso);
    gboolean outside_range = connected &&
        (strcmp(selected_iso, calendar_string(c->snapshot, "range_start"))<0 ||
         strcmp(selected_iso, calendar_string(c->snapshot, "range_end"))>=0);
    if (!connected || outside_range || !c->agenda || !c->agenda->len) {
        calendar_box(cr, 24, 448, 384, 112, 14, "#100b0e");
        const gchar *heading = !connected ? "Calendar not connected" : outside_range ? "Beyond the synced dates" : "No events";
        const gchar *line1 = !connected ? "Connect Google Calendar to see your day" : outside_range ? "Browse a date within the synced calendar" : "No events on this day.";
        const gchar *line2 = !connected ? "alongside your calendar." : outside_range ? "or open Google Calendar below." : "Select another date above.";
        calendar_text(cr, heading, 42, 466, 348, 15, "#fff7fb", TRUE, FALSE);
        calendar_text(cr, line1, 42, 495, 348, 12, "#c9b7c1", FALSE, FALSE);
        calendar_text(cr, line2, 42, 515, 348, 12, "#c9b7c1", FALSE, FALSE);
    } else {
        for (guint slot=0; slot<2 && slot+c->offset<c->agenda->len; slot++) {
            JsonObject *event = g_ptr_array_index(c->agenda, slot+c->offset);
            gint y=448+slot*55;
            calendar_box(cr, 24, y, 384, 49, 12, "#100b0e");
            calendar_box(cr, 24, y+10, 3, 29, 1, slot ? "#f2b8d2" : "#f2b8d2");
            calendar_text(cr, calendar_string(event, "summary"), 40, y+7, 348, 13, "#fff7fb", TRUE, FALSE);
            const gchar *where = calendar_string(event, "location");
            gchar *detail = *where ? g_strdup_printf("%s · %s", calendar_string(event, "time"), where)
                : g_strdup(calendar_string(event, "time"));
            calendar_text(cr, detail, 40, y+28, 348, 10, "#c9b7c1", FALSE, FALSE);
            g_free(detail);
        }
        if (c->agenda->len>2) {
            gchar count[96];
            g_snprintf(count, sizeof(count), "%d–%d of %u · scroll for more", c->offset+1,
                MIN(c->offset+2, (gint)c->agenda->len), c->agenda->len);
            calendar_text(cr, count, 24, 559, 384, 9, "#c9b7c1", FALSE, TRUE);
        }
    }
    calendar_box(cr, 24, 582, 250, 32, 10, c->hover_action==3 ? "#ffdae9" : "#f2b8d2");
    calendar_text(cr, connected ? "Open Google Calendar ↗" : "Connect Google Calendar",
        24, 590, 250, 11, "#000000", TRUE, TRUE);
    if (connected) {
        calendar_box(cr, 284, 582, 36, 32, 10, c->hover_action==6 ? "#34202b" : "#100b0e");
        calendar_text(cr, "↻", 284, 587, 36, 17, "#f2b8d2", FALSE, TRUE);
    }
    calendar_box(cr, 330, 582, 78, 32, 10, c->hover_action==4 ? "#34202b" : "#100b0e");
    calendar_text(cr, "Today", 330, 590, 78, 11, "#f2b8d2", TRUE, TRUE);
}

static gint calendar_action(gdouble x, gdouble y)
{
    if (y>=26 && y<62) {
        if (x>=316 && x<352) return 1;
        if (x>=362 && x<398) return 2;
    }
    if (y>=582 && y<614) {
        if (x>=24 && x<274) return 3;
        if (x>=330 && x<408) return 4;
        if (x>=284 && x<320) return 6;
    }
    if (y>=412 && y<438 && x>=344 && x<408) return 5;
    return 0;
}

static gint calendar_cell(gdouble x, gdouble y)
{
    if (x<27 || x>=405 || y<CAL_GRID_Y || y>=CAL_GRID_Y+6*CAL_CELL_H)
        return -1;
    return ((gint)y-CAL_GRID_Y)/CAL_CELL_H*7+((gint)x-27)/CAL_CELL_W;
}

static void calendar_month(gint delta)
{
    CalendarCard *c = &calendar_card;
    GDate first;
    g_date_clear(&first, 1);
    g_date_set_dmy(&first, 1, c->month, c->year);
    if (delta<0 && c->year>1901)
        g_date_subtract_months(&first, 1);
    else if (delta>0 && c->year<9998)
        g_date_add_months(&first, 1);
    c->selected = first;
    c->year = g_date_get_year(&first);
    c->month = g_date_get_month(&first);
    if (c->year == g_date_get_year(&c->today) &&
        c->month == (gint)g_date_get_month(&c->today))
        c->selected = c->today;
    c->offset = 0;
    calendar_index();
}

static gboolean calendar_motion(GtkWidget *widget, GdkEventMotion *event, gpointer data)
{
    (void)widget; (void)data;
    if (!card.is_calendar) return FALSE;
    calendar_card.hover_day = calendar_cell(event->x, event->y);
    calendar_card.hover_action = calendar_action(event->x, event->y);
    gtk_widget_queue_draw(card.canvas);
    return FALSE;
}

static gboolean calendar_click(GtkWidget *widget, GdkEventButton *event, gpointer data)
{
    (void)widget; (void)data;
    if (!card.is_calendar || event->button!=1 || card.progress<0.98) return FALSE;
    CalendarCard *c = &calendar_card;
    gint action = calendar_action(event->x, event->y);
    gint cell = calendar_cell(event->x, event->y);
    if (action==1 || action==2) {
        calendar_month(action==1 ? -1 : 1);
    } else if (action==4) {
        calendar_init();
        calendar_select_today();
    } else if (action==3) {
        const gchar *status = calendar_string(c->snapshot, "status");
        if (!strcmp(status, "ready") || !strcmp(status, "offline"))
            g_app_info_launch_default_for_uri("https://calendar.google.com/calendar/u/0/r", NULL, NULL);
        else
            calendar_spawn("--connect");
        animate(0);
    } else if (action==5) {
        calendar_spawn("--connect");
        animate(0);
    } else if (action==6) {
        calendar_sync(TRUE);
    } else if (cell>=0) {
        c->selected=c->grid_start;
        g_date_add_days(&c->selected, cell);
        c->year=g_date_get_year(&c->selected);
        c->month=g_date_get_month(&c->selected);
        c->offset=0;
        calendar_index();
    }
    gtk_widget_queue_draw(card.canvas);
    return TRUE;
}

static gboolean calendar_scroll(GtkWidget *widget, GdkEventScroll *event, gpointer data)
{
    (void)widget; (void)data;
    if (!card.is_calendar || card.progress<0.98) return FALSE;
    gint delta = event->direction==GDK_SCROLL_UP ? -1 : 1;
    if (event->direction==GDK_SCROLL_SMOOTH) {
        if (fabs(event->delta_y)<0.5) return TRUE;
        delta = event->delta_y<0 ? -1 : 1;
    }
    if (event->y>=440 && calendar_card.agenda && calendar_card.agenda->len>2)
        calendar_card.offset=CLAMP(calendar_card.offset+delta, 0, (gint)calendar_card.agenda->len-2);
    else
        calendar_month(delta);
    gtk_widget_queue_draw(card.canvas);
    return TRUE;
}
