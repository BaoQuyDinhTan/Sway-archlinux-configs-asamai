/* Build with the same pkg-config flags as hover-cards.c and run headlessly. */
#include "../hover-cards.c"
#include <glib/gstdio.h>

int main(void)
{
    CalendarCard *c = &calendar_card;
    /* Keep the test independent of subscription files and network access. */
    c->last_spawn = g_get_monotonic_time();
    g_date_set_dmy(&c->today, 31, G_DATE_JANUARY, 2026);
    calendar_select_today();

    calendar_month(1);
    g_assert_cmpint(c->month, ==, G_DATE_FEBRUARY);
    g_assert_cmpuint(g_date_get_day(&c->selected), ==, 1);
    calendar_month(-1);
    g_assert_cmpint(g_date_compare(&c->selected, &c->today), ==, 0);

    calendar_month(-1);
    g_assert_cmpint(c->year, ==, 2025);
    g_assert_cmpint(c->month, ==, G_DATE_DECEMBER);
    calendar_month(1);
    g_assert_cmpint(g_date_compare(&c->selected, &c->today), ==, 0);

    /* Read the current date as opening does, without loading an agenda. */
    GDateTime *now = g_date_time_new_now_local();
    g_date_set_dmy(&c->today, g_date_time_get_day_of_month(now),
        g_date_time_get_month(now), g_date_time_get_year(now));
    g_date_time_unref(now);
    c->selected = c->today;
    g_date_set_day(&c->selected, g_date_get_day(&c->today)==1 ? 2 : 1);
    c->offset = 4;
    c->hover_day = 12;
    c->hover_action = 2;
    calendar_select_today();
    g_assert_cmpint(g_date_compare(&c->selected, &c->today), ==, 0);
    g_assert_cmpint(c->offset, ==, 0);
    g_assert_cmpint(c->hover_day, ==, -1);
    g_assert_cmpint(c->hover_action, ==, 0);

    /* Opening must reset a browsed month; regular refresh must preserve it.
     * Redirect cache lookup to a temporary, empty home for this process only. */
    gchar *temporary_home = g_dir_make_tmp("calendar-selection-test-XXXXXX", NULL);
    g_assert_nonnull(temporary_home);
    g_setenv("HOME", temporary_home, TRUE);
    calendar_month(1);
    calendar_open();
    g_assert_cmpint(g_date_compare(&c->selected, &c->today), ==, 0);
    calendar_month(1);
    GDate browsed = c->selected;
    calendar_init();
    g_assert_cmpint(g_date_compare(&c->selected, &browsed), ==, 0);
    g_rmdir(temporary_home);
    g_free(temporary_home);
    g_print("Passed: return to today from either direction, year boundaries, reopen reset, hover/agenda reset, and preserving the browsed date during refresh.\n");
    return 0;
}
