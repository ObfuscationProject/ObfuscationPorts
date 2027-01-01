// SPDX-License-Identifier: GPL-2.0-only
// Included by fbtk/text.c, which owns the widget's UTF-8 byte offsets.
#include "desktop.h"

void native_address(void* target, const char* text)
{
    fbtk_widget_t* w = target;
    size_t n = strlen(text);
    if (!n || n > 16384 || (size_t)w->u.text.len > 16384 - n || strpbrk(text, "\r\n\t"))
    {
        return;
    }
    size_t pos = w->u.text.idx;
    char* buffer = realloc(w->u.text.text, w->u.text.len + n + 1);
    if (!buffer)
    {
        return;
    }
    memmove(buffer + pos + n, buffer + pos, w->u.text.len - pos + 1);
    memcpy(buffer + pos, text, n);
    w->u.text.text = buffer;
    w->u.text.len += n;
    w->u.text.idx += n;
    plot_font_style_t font;
    int height, padding;
    fb_text_font_style(w, &height, &padding, &font);
    fb_font_width(&font, buffer, w->u.text.len, &w->u.text.width);
    fb_font_width(&font, buffer, w->u.text.idx, &w->u.text.idx_offset);
    fbtk_set_caret(w, true, padding + w->u.text.idx_offset, padding, height, fb_text_input_remove_caret_cb);
    fbtk_request_redraw(w);
}

void native_draw(int x, int y, int height, const char* text)
{
    if (!window_list || !window_list->url)
    {
        return;
    }
    fbtk_widget_t* w = window_list->url;
    nsfb_t* fb = fbtk_get_nsfb(w);
    plot_font_style_t font;
    int h, padding, width = 0;
    fb_text_font_style(w, &h, &padding, &font);
    font.background = 0xffffffff;
    font.foreground = 0xff702000;
    fb_font_width(&font, text, strlen(text), &width);
    nsfb_bbox_t box = {x, y, x + width + 2, y + h + 2};
    nsfb_plot_rectangle_fill(fb, &box, font.background);
    box.y0 = box.y1 - 2;
    nsfb_plot_rectangle_fill(fb, &box, font.foreground);
    struct redraw_context ctx = {.interactive = true, .plot = &fb_plotters};
    ctx.plot->text(&ctx, &font, x, y + h * 3 / 4 + 1, text, strlen(text));
}
