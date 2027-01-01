# SPDX-License-Identifier: GPL-2.0-only
"""Zero-context changes against the pinned 3.11 sources. Line numbers refer to the original files."""


def edit(path, *changes):
    lines = path.read_text().splitlines(keepends=True)
    for first, last, anchor, code in sorted(changes, reverse=True):
        if anchor not in lines[first - 1]:
            raise ValueError(f"unexpected source at {path}:{first}")
        lines[first - 1:last] = [code + "\n"] if code else []
    path.write_text("".join(lines))


def patch(src):
    fb = src / "frontends/framebuffer"
    edit(fb / "gui.c",
         (60, 59, "", '#include "content/backing_store.h"\n#include "profile.h"'),
         (68, 67, "window_list", """#include "desktop.h"
#include "netsurf/bitmap.h"
#include "window.h"
bool native_password;
void* native_textarea;
const char* native_delivery;"""),
         (637, 636, "fbtk_redraw", """        struct gui_window* g = window_list;
        int x, y, h;
        fbtk_widget_t* target = NULL;
        if (g && g->url && fbtk_get_caret(g->url, &x, &y, &h))
        {
            target = g->url;
            int edge = fbtk_get_width(target) - (fbtk_get_height(target) - h);
            if (x > edge)
            {
                x = edge;
            }
        }
        else if (g && fbtk_get_caret(g->browser, &x, &y, &h))
        {
            struct browser_widget_s* view = fbtk_get_userpw(g->browser);
            target = g->browser;
            x -= view->scrollx;
            y -= view->scrolly;
        }
        else if (g)
        {
            // A selection in a form can hide its caret. Let the focused
            // document handle paste without enabling composition.
            target = g->browser;
            x = y = h = 0;
        }
        if (target)
        {
            void* owner = h && target == g->browser && native_textarea ? native_textarea : target;
            native_field(owner, !h || (target == g->browser && native_password),
                           x + fbtk_get_absx(target), y + fbtk_get_absy(target), h);
            native_delivery = native_take();
            if (native_delivery)
            {
                if (target == g->url)
                {
                    native_address(target, native_delivery);
                }
                else
                {
                    browser_window_key_press(g->bw, NS_KEY_PASTE);
                }
                native_delivery = NULL;
            }
        }
        else
        {
            native_field(NULL, false, 0, 0, 0);
        }"""),
         (1185, 1185, "framebuffer_set_cursor", "    native_cursor(NW_CURSOR_TEXT);"),
         (1192, 1192, "framebuffer_set_cursor", "    native_cursor(NW_CURSOR_ARROW);"),
         (1960, 1959, "static", """static void page_title(struct gui_window* g, const char* text)
{
    native_title(text);
}
"""),
         (1963, 1987, "switch", """    unsigned cursor = NW_CURSOR_ARROW;
    switch (shape)
    {
        case GUI_POINTER_POINT:
            cursor = NW_CURSOR_HAND;
            break;
        case GUI_POINTER_CARET:
            cursor = NW_CURSOR_TEXT;
            break;
        case GUI_POINTER_PROGRESS:
            cursor = NW_CURSOR_WAIT;
            break;
        case GUI_POINTER_MOVE:
            cursor = NW_CURSOR_MOVE;
            break;
        default:
            break;
    }
    native_cursor(cursor);"""),
         (2161, 2160, ".set_pointer", "        .set_title = page_title,"),
         (471, 471, "fetype", "    if (type == NSFB_SURFACE_NATIVE)\n    {"),
         (461, 461, "fetype", ""),
         (559, 568, "defaults", ""),
         (2189, 2188, ".misc", "        .llcache = filesystem_llcache_table,"),
         (2198, 2197, "netsurf_register", """    if (argc == 2 && !strcmp(argv[1], "--version"))
    {
        puts("NetSurf 3.11");
        return 0;
    }
    register_surfaces();"""),
         (2229, 2228, "netsurf_init",
          "    bitmap_set_format(&(bitmap_fmt_t){.layout = BITMAP_LAYOUT_ABGR8888});"),
         (2219, 2218, "", """    if (!user_profile())
    {
        die("NetSurf needs a writable home directory");
    }"""),
         (2251, 2250, "enable_oskb", "    if (nsoption_bool(fb_osk))"))

    edit(fb / "fbtk/fbtk.c",
         (391, 390, "/*", '#include "desktop.h"\n#include "window.h"'),
         (395, 404, "root", "    native_cursor(NW_CURSOR_ARROW);"))

    # FBTK ships a British shift table. Use the desktop's US symbol positions.
    event = fb / "fbtk/event.c"
    table = event.read_text().splitlines(keepends=True)
    for line, old, new in [(286, "'@'", """'"'"""), (288, """'"', 243""", "'@', '#'"), (292, "254", "'~'")]:
        if old not in table[line - 1]:
            raise ValueError("unexpected FBTK keymap")
        table[line - 1] = table[line - 1].replace(old, new)
    event.write_text("".join(table))

    # Let absent variants use the default face and retry missing glyphs
    # with the system CJK face before doing either measurement or rendering.
    edit(fb / "font_freetype.c",
         (130, 130, "filepath_sfind", """        if (!filepath_sfind(respaths, buf, fontname))
        {
            free(newf);
            return NULL;
        }"""),
         (417, 416, "LookupScaler", """        if (!glyph_index)
        {
            fb_face = fb_faces[FB_FACE_MONOSPACE];
            srec.face_id = fb_face;
            glyph_index = FTC_CMapCache_Lookup(ft_cmap_cache, srec.face_id, fb_face->cidx, ucs4);
        }"""))

    # Keep verification mandatory, including on retries. A normal fetch
    # error displays the reason without offering a certificate exception.
    edit(src / "content/fetchers/curl.c",
         (1248, 1257, "cert_permissions", "    {"),
         (1616, 1618, "certificate", """        fetch_msg msg = {.type = FETCH_ERROR};
        msg.data.error = "NetSurf could not verify this site's certificate. The connection was refused.";"""))

    # Bound both live cookies and saved rows. Replacing or expiring an
    # existing cookie remains possible when the jar is full.
    edit(src / "content/urldb.c",
         (2261, 2260, "static", "static unsigned cookie_count;"),
         (2273, 2272, "domain", """    if (strlen(c->name) + strlen(c->value) + strlen(c->domain) + strlen(c->path) +
        (c->comment ? strlen(c->comment) : 0) > 4096)
    {
        urldb_free_cookie(c);
        return false;
    }"""),
         (2334, 2333, "free_cookie", "            cookie_count--;"),
         (2355, 2354, "cookies_end", """        if (cookie_count >= 128)
        {
            urldb_free_cookie(c);
            return false;
        }
        cookie_count++;"""),
         (2570, 2569, "free_cookie", "                cookie_count--;"),
         (2639, 2638, "", """                if (p->url && nsurl_length(p->url) > 4096)
                {
                    continue;
                }"""))

    # Reserve the incoming bytes before eviction and avoid large sparse
    # block files on small home volumes.
    edit(src / "content/fs_backing_store.c",
         (577, 577, "store_evict", "static nserror store_evict(struct store_state *state, size_t incoming)"),
         (586, 586, "state->limit", "    if (state->total_alloc <= state->limit - incoming)\n    {"),
         (991, 991, "store_evict", """    if (!datalen || datalen > state->hysteresis || datalen > state->limit)
    {
        return NSERROR_NOSPACE;
    }
    ret = store_evict(state, datalen);"""),
         (996, 995, "hashmap_lookup", """    if (state->total_alloc > state->limit - datalen)
    {
        return NSERROR_NOSPACE;
    }"""),
         (929, 959, "/**", ""),
         (1031, 1035, "small block", ""))

    # Ask the field itself before publishing a caret. Never send surrounding text.
    edit(src / "desktop/textarea.c",
         (26, 25, "", '#include "desktop.h"'),
         *((line, line - 1, "TEXTAREA_CARET_SET_POS",
            "            native_textarea = ta;\n            native_password = (ta->flags & TEXTAREA_PASSWORD) != 0;") for line in (472, 764)))
    edit(fb / "clipboard.c",
         (36, 41, "static", '#include "desktop.h"'),
         (51, 66, "*buffer", """    *buffer = native_delivery ? strdup(native_delivery) : NULL;
    *length = *buffer ? strlen(*buffer) : 0;"""),
         (81, 97, "gui_clipboard", "    native_copy(buffer, length);"))
    edit(fb / "fbtk/text.c",
         (295, 294, "/**", '#include "address.h"'),
         (306, 306, "temp", ""),
         (352, 357, "memmove", """        {
            int end = widget->u.text.idx;
            char* bytes = widget->u.text.text;
            int start = end - 1;
            while (start && (bytes[start] & 0xc0) == 0x80)
            {
                start--;
            }
            memmove(bytes + start, bytes + end, widget->u.text.len - end + 1);
            widget->u.text.idx = start;
            widget->u.text.len -= end - start;
        }"""),
         (372, 372, "idx++", """            {
                do
                {
                    widget->u.text.idx++;
                } while ((widget->u.text.text[widget->u.text.idx] & 0xc0) == 0x80);
            }"""),
         (383, 383, "idx--", """            {
                do
                {
                    widget->u.text.idx--;
                } while (widget->u.text.idx && (widget->u.text.text[widget->u.text.idx] & 0xc0) == 0x80);
            }"""),
         (434, 434, "NSFB_KEY_u", """            if (value == NSFB_KEY_c || value == NSFB_KEY_x)
            {
                native_copy(widget->u.text.text, widget->u.text.len);
            }
            if (value == NSFB_KEY_x || value == NSFB_KEY_u)
            {"""),
         (445, 464, "allow", """        {
            int ch = fbtk_keycode_to_ucs4(value, modifier);
            if (ch >= 32 && ch < 127)
            {
                native_address(widget, (char[]){ch, 0});
            }
            break;
        }"""))
