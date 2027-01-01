// SPDX-License-Identifier: GPL-2.0-only
#define _GNU_SOURCE
// clang-format off
#include <stdbool.h>
// clang-format on
#include "surface.h"

#include "desktop.h"
#include "libnsfb.h"
#include "libnsfb_event.h"
#include "plot.h"
#include "window.h"

#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct picture
{
    struct nw_buffer buffer;
    uint8_t* map;
    bool busy;
};

static struct
{
    int fd;
    uint32_t id, configure, press, max_pixels, cursor;
    bool focus, quit, full, dirty, shift, ctrl;
    unsigned buttons;
    struct picture pair[2];
    nsfb_bbox_t damage;
    nsfb_event_t queue[64];
    unsigned count, head;
    uint32_t repeat, repeat_serial, modifiers;
    int64_t due;
} win = {.fd = -1};

static int64_t ticks(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

#include "input.h"

static void discard(struct picture* pic)
{
    if (pic->map)
    {
        munmap(pic->map, pic->buffer.length);
    }
    if (pic->buffer.buffer)
    {
        ioctl(win.fd, NW_IOC_DESTROY_BUFFER, (unsigned long)pic->buffer.buffer);
    }
    *pic = (struct picture){0};
}

static bool acquire(struct picture* pic, nsfb_t* fb)
{
    if (pic->map && pic->buffer.width == (unsigned)fb->width && pic->buffer.height == (unsigned)fb->height)
    {
        return true;
    }
    discard(pic);
    struct nw_buffer b =
        {.size = sizeof(b), .window = win.id, .width = fb->width, .height = fb->height, .format = NW_FORMAT_XRGB8888};
    if (ioctl(win.fd, NW_IOC_CREATE_BUFFER, &b))
    {
        return false;
    }
    pic->buffer = b;
    if (b.pitch < (uint32_t)fb->linelen || b.length < (uint64_t)b.pitch * b.height || b.length > SIZE_MAX)
    {
        discard(pic);
        errno = EINVAL;
        return false;
    }
    void* map = mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, win.fd, b.offset);
    if (map == MAP_FAILED)
    {
        int err = errno;
        discard(pic);
        errno = err;
        return false;
    }
    pic->map = map;
    return true;
}

static int geometry(nsfb_t* fb, int width, int height, enum nsfb_format_e format)
{
    if (format != NSFB_FMT_XRGB8888 || width < 300 || height < 200 || width > 8192 || height > 8192
        || width * height > 2097152)
    {
        return -1;
    }
    uint8_t* canvas = calloc(width * height, 4);
    if (!canvas)
    {
        return -1;
    }
    for (int i = 0; i < 2; i++)
    {
        if (!win.pair[i].busy)
        {
            discard(&win.pair[i]);
        }
    }
    free(fb->ptr);
    fb->ptr = canvas;
    fb->width = width;
    fb->height = height;
    fb->linelen = 4 * width;
    fb->clip = (nsfb_bbox_t){0, 0, width, height};
    win.full = true;
    return 0;
}

void native_title(const char* title)
{
    if (!win.id)
    {
        return;
    }
    struct nw_set attributes = {.size = sizeof(attributes), .window = win.id, .fields = NW_SET_TITLE};
    if (!title || !*title)
    {
        title = "NetSurf";
    }
    size_t n = strlen(title);
    if (n >= sizeof(attributes.title))
    {
        n = sizeof(attributes.title) - 1;
        while ((title[n] & 0xc0) == 0x80)
        {
            n--;
        }
    }
    memcpy(attributes.title, title, n);
    for (size_t i = 0; i < n; i++)
    {
        if ((unsigned char)attributes.title[i] < 32)
        {
            attributes.title[i] = ' ';
        }
    }
    ioctl(win.fd, NW_IOC_SET_WINDOW, &attributes);
}

void native_cursor(unsigned shape)
{
    if (!win.id || shape == win.cursor)
    {
        return;
    }
    struct nw_set attributes = {.size = sizeof(attributes), .window = win.id, .fields = NW_SET_CURSOR, .cursor = shape};
    if (!ioctl(win.fd, NW_IOC_SET_WINDOW, &attributes))
    {
        win.cursor = shape;
    }
}

static int initialise(nsfb_t* fb)
{
    const char* desktop = getenv("OK_DESKTOP");
    if (!desktop)
    {
        return -1;
    }
    char* end;
    unsigned long number = strtoul(desktop, &end, 10);
    if (*end || !number || number > UINT32_MAX)
    {
        return -1;
    }
    win.fd = open("/dev/windows", O_RDWR | O_CLOEXEC | O_NONBLOCK);
    if (win.fd < 0)
    {
        return -1;
    }
    struct nw_connect join =
        {.size = sizeof(join), .version = NW_UAPI_VERSION, .role = NW_ROLE_PROGRAM, .desktop = number};
    struct nw_budget budget = {.size = sizeof(budget)};
    if (ioctl(win.fd, NW_IOC_CONNECT, &join) || ioctl(win.fd, NW_IOC_GET_BUDGET, &budget))
    {
        return -1;
    }
    win.max_pixels = budget.max_pixels < 2097152 ? budget.max_pixels : 2097152;
    struct nw_create create =
        {.size = sizeof(create), .kind = NW_KIND_TOPLEVEL, .width = fb->width, .height = fb->height};
    if (ioctl(win.fd, NW_IOC_CREATE_WINDOW, &create))
    {
        return -1;
    }
    win.id = create.window;
    // A normal toplevel gets the compositor's frame, controls and resize grips.
    struct nw_set attributes = {
        .size = sizeof(attributes),
        .window = win.id,
        .fields = NW_SET_TITLE | NW_SET_APPLICATION | NW_SET_LIMITS,
        .minimum_width = 300,
        .minimum_height = 200,
        .application = "org.netsurf.browser",
        .title = "NetSurf"
    };
    return ioctl(win.fd, NW_IOC_SET_WINDOW, &attributes);
}

static int finalise(nsfb_t* fb)
{
    retire();
    if (win.id)
    {
        ioctl(win.fd, NW_IOC_DESTROY_WINDOW, (unsigned long)win.id);
    }
    for (int i = 0; i < 2; i++)
    {
        discard(&win.pair[i]);
    }
    if (win.fd >= 0)
    {
        close(win.fd);
    }
    win.id = 0;
    win.fd = -1;
    free(fb->ptr);
    return 0;
}

static int update(nsfb_t* fb, nsfb_bbox_t* box)
{
    if (!box)
    {
        win.full = true;
        return 0;
    }
    nsfb_bbox_t r = *box;
    if (r.x0 < 0)
    {
        r.x0 = 0;
    }
    if (r.y0 < 0)
    {
        r.y0 = 0;
    }
    if (r.x1 > fb->width)
    {
        r.x1 = fb->width;
    }
    if (r.y1 > fb->height)
    {
        r.y1 = fb->height;
    }
    if (r.x0 >= r.x1 || r.y0 >= r.y1)
    {
        return 0;
    }
    if (!win.dirty)
    {
        win.damage = r;
    }
    else
    {
        if (r.x0 < win.damage.x0)
        {
            win.damage.x0 = r.x0;
        }
        if (r.y0 < win.damage.y0)
        {
            win.damage.y0 = r.y0;
        }
        if (r.x1 > win.damage.x1)
        {
            win.damage.x1 = r.x1;
        }
        if (r.y1 > win.damage.y1)
        {
            win.damage.y1 = r.y1;
        }
    }
    win.dirty = true;
    return 0;
}

static void paint(nsfb_t* fb)
{
    struct picture* pic = win.pair[0].busy ? &win.pair[1] : &win.pair[0];
    if (pic->busy || (!win.full && !win.dirty))
    {
        return;
    }
    if (!acquire(pic, fb))
    {
        if (errno != ENOSPC && errno != ENOMEM && errno != EAGAIN)
        {
            win.quit = true;
        }
        return;
    }
    // A released buffer can be arbitrarily old. Give it a complete image
    // while reporting only changes since the most recent presentation.
    for (int y = 0; y < fb->height; y++)
    {
        memcpy(pic->map + (size_t)y * pic->buffer.pitch, fb->ptr + (size_t)y * fb->linelen, fb->linelen);
    }
    if (editor.preedit[0])
    {
        uint8_t* canvas = fb->ptr;
        nsfb_bbox_t clip = fb->clip;
        int pitch = fb->linelen;
        fb->ptr = pic->map;
        fb->linelen = pic->buffer.pitch;
        fb->clip = (nsfb_bbox_t){0, 0, fb->width, fb->height};
        native_draw(editor.caret.x, editor.caret.y, editor.caret.height, editor.preedit);
        fb->ptr = canvas;
        fb->linelen = pitch;
        fb->clip = clip;
    }
    struct nw_present show =
        {.size = sizeof(show), .window = win.id, .buffer = pic->buffer.buffer, .serial = win.configure};
    if (!win.full)
    {
        nsfb_bbox_t r = win.damage;
        show.damage_count = 1;
        show.damage[0] = (struct nw_rectangle){r.x0, r.y0, r.x1 - r.x0, r.y1 - r.y0};
    }
    if (ioctl(win.fd, NW_IOC_PRESENT, &show))
    {
        if (errno != EAGAIN && errno != EBUSY && errno != EINTR)
        {
            win.quit = true;
        }
        return;
    }
    win.configure = 0;
    win.dirty = win.full = false;
    pic->busy = true;
}

static void enqueue(nsfb_event_t event)
{
    // Drain this bounded expansion of one device record before reading another.
    if (win.count < 64)
    {
        win.queue[(win.head + win.count++) % 64] = event;
    }
}

static void key(int code, bool pressed)
{
    if (code)
    {
        enqueue((nsfb_event_t){.type = pressed ? NSFB_EVENT_KEY_DOWN : NSFB_EVENT_KEY_UP, .value.keycode = code});
    }
}

static void move(int x, int y)
{
    enqueue((nsfb_event_t){.type = NSFB_EVENT_MOVE_ABSOLUTE, .value.vector = {x, y, 0}});
}

static void modifiers(bool shift, bool ctrl)
{
    if (win.shift != shift)
    {
        key(NSFB_KEY_LSHIFT, shift);
    }
    if (win.ctrl != ctrl)
    {
        key(NSFB_KEY_LCTRL, ctrl);
    }
    win.shift = shift;
    win.ctrl = ctrl;
}

static int translate(unsigned code, uint32_t mask)
{
    // Physical evdev rows in the desktop's US layout.
    if (code >= 2 && code <= 13)
    {
        return "1234567890-="[code - 2];
    }
    if (code >= 16 && code <= 27)
    {
        return "qwertyuiop[]"[code - 16];
    }
    if (code >= 30 && code <= 41)
    {
        return "asdfghjkl;'`"[code - 30];
    }
    if (code >= 43 && code <= 53)
    {
        return "\\zxcvbnm,./"[code - 43];
    }
    if ((mask & NW_MODIFIER_NUM_LOCK) && code >= 71 && code <= 83)
    {
        return "789-456+1230."[code - 71];
    }
    static const int special[] = {
        [1] = 27,
        [14] = 8,
        [15] = 9,
        [28] = 13,
        [55] = '*',
        [57] = ' ',
        [74] = '-',
        [78] = '+',
        [96] = 13,
        [98] = '/',
        [102] = NSFB_KEY_HOME,
        NSFB_KEY_UP,
        NSFB_KEY_PAGEUP,
        NSFB_KEY_LEFT,
        NSFB_KEY_RIGHT,
        NSFB_KEY_END,
        NSFB_KEY_DOWN,
        NSFB_KEY_PAGEDOWN,
        NSFB_KEY_INSERT,
        NSFB_KEY_DELETE
    };
    return code < sizeof(special) / sizeof(*special) ? special[code] : 0;
}

static void press(unsigned code, uint32_t mask)
{
    int k = translate(code, mask);
    bool ctrl = mask & NW_MODIFIER_CONTROL;
    bool upper = mask & NW_MODIFIER_SHIFT;
    if (!ctrl && k >= 'a' && k <= 'z' && (mask & NW_MODIFIER_CAPS_LOCK))
    {
        upper = !upper;
    }
    modifiers(upper, ctrl);
    if (ctrl && k == 'v')
    {
        paste();
    }
    else
    {
        key(k, true);
    }
}

static void keyboard(const struct nw_event* e)
{
    unsigned code = e->values[0];
    win.modifiers = e->modifiers;
    if (e->type == NW_EVENT_KEY && !e->values[1])
    {
        if (e->serial == win.repeat_serial)
        {
            win.repeat = 0;
        }
        key(translate(code, e->modifiers), false);
        modifiers(e->modifiers & NW_MODIFIER_SHIFT, e->modifiers & NW_MODIFIER_CONTROL);
        return;
    }
    if (!decision(e))
    {
        return;
    }
    win.press = e->serial;
    if (code == 15)
    {
        retire();
    }
    int k = translate(code, e->modifiers);
    if (!k)
    {
        return;
    }
    press(code, e->modifiers);
    win.repeat = 0;
    if (!(e->modifiers & NW_MODIFIER_CONTROL) && k != 13 && k != 9 && k != 27)
    {
        win.repeat = code;
        win.repeat_serial = e->serial;
        win.due = ticks() + 450;
    }
}

static void reset(void)
{
    retire();
    win.press = win.repeat = 0;
    modifiers(false, false);
    if (win.buttons & 1)
    {
        key(NSFB_KEY_MOUSE_1, false);
    }
    if (win.buttons & 2)
    {
        key(NSFB_KEY_MOUSE_3, false);
    }
    win.buttons = 0;
}

static void event(nsfb_t* fb, const struct nw_event* e)
{
    const int32_t* v = e->values;
    switch (e->type)
    {
        case NW_EVENT_CLOSE:
        case NW_EVENT_DESKTOP_ENDED:
            win.quit = true;
            break;
        case NW_EVENT_CONFIGURE:
        {
            win.configure = e->serial;
            int width = v[0], height = v[1];
            if (width < 300 || height < 200 || width > 8192 || height > 8192)
            {
                break;
            }
            if ((uint32_t)(width * height) > win.max_pixels)
            {
                height = win.max_pixels / width;
            }
            if (height >= 200 && (fb->width != width || fb->height != height))
            {
                enqueue((nsfb_event_t){.type = NSFB_EVENT_RESIZE, .value.resize = {width, height}});
            }
            win.full = true;
            break;
        }
        case NW_EVENT_BUFFER_RELEASED:
            for (int i = 0; i < 2; i++)
            {
                struct picture* p = &win.pair[i];
                if (p->buffer.buffer == (uint32_t)v[0])
                {
                    p->busy = false;
                }
            }
            break;
        case NW_EVENT_FOCUS:
            win.focus = v[0] != 0;
            if (!win.focus)
            {
                reset();
            }
            break;
        case NW_EVENT_SYNC_LOST:
            reset();
            win.focus = e->window == win.id;
            break;
        case NW_EVENT_TEXT_FIELD:
            if (!e->field)
            {
                retire();
            }
            break;
        case NW_EVENT_KEY:
        case NW_EVENT_KEY_CONSUMED:
            keyboard(e);
            break;
        case NW_EVENT_REPEAT_STOP:
            if (e->serial == win.repeat_serial)
            {
                win.repeat = 0;
            }
            break;
        case NW_EVENT_POINTER:
            if (v[2] || win.buttons)
            {
                move(v[0], v[1]);
            }
            break;
        case NW_EVENT_BUTTON:
        {
            retire();
            win.repeat = 0;
            modifiers(false, false);
            move(v[2], v[3]);
            if (v[1])
            {
                win.press = e->serial;
            }
            if (v[0] == 0x110 || v[0] == 0x111)
            {
                unsigned bit = v[0] == 0x110 ? 1 : 2;
                if (v[1])
                {
                    win.buttons |= bit;
                }
                else
                {
                    win.buttons &= ~bit;
                }
                key(bit == 1 ? NSFB_KEY_MOUSE_1 : NSFB_KEY_MOUSE_3, v[1]);
            }
            break;
        }
        case NW_EVENT_WHEEL:
        {
            retire();
            move(v[2], v[3]);
            int k = v[0] > 0 ? NSFB_KEY_MOUSE_4 : NSFB_KEY_MOUSE_5;
            for (int i = 0; i < 30 && (v[0] > i || v[0] < -i); i++)
            {
                key(k, true);
                key(k, false);
            }
            break;
        }
    }
}

static bool input(nsfb_t* fb, nsfb_event_t* out, int timeout)
{
    if (!win.count)
    {
        acknowledge_key();
        paint(fb);
        struct nw_event e;
        ssize_t n = read(win.fd, &e, sizeof(e));
        if (n < 0 && errno == EAGAIN)
        {
            connect_engine();
            bool repeat = win.repeat && !editor.pending && !editor.used && !editor.preedit[0];
            if (timeout < 0 || timeout > 250)
            {
                timeout = 250;
            }
            if (repeat)
            {
                int64_t left = win.due - ticks();
                if (left < timeout)
                {
                    timeout = left > 0 ? (int)left : 0;
                }
            }
            struct pollfd fds[] = {
                {.fd = win.fd, .events = POLLIN},
                {.fd = editor.pending ? -1 : editor.fd, .events = POLLIN}
            };
            int r = poll(fds, 2, win.quit ? 0 : timeout);
            if (r < 0 && errno != EINTR)
            {
                win.quit = true;
            }
            if (fds[0].revents)
            {
                n = read(win.fd, &e, sizeof(e));
            }
            else
            {
                if (fds[1].revents && !receive_edit())
                {
                    retire();
                    editor.retry = ticks() + 1000;
                }
                else if (!r && repeat && ticks() >= win.due)
                {
                    press(win.repeat, win.modifiers);
                    win.due = ticks() + 40;
                    if (editor.field && !send_request(refresh, 0))
                    {
                        retire();
                    }
                }
                n = -1;
                errno = EAGAIN;
            }
        }
        if (n == sizeof(e) && e.size == sizeof(e))
        {
            event(fb, &e);
        }
        else if (n >= 0 || (errno != EAGAIN && errno != EINTR))
        {
            win.quit = true;
        }
    }
    if (win.quit)
    {
        *out = (nsfb_event_t){.type = NSFB_EVENT_CONTROL, .value.controlcode = NSFB_CONTROL_QUIT};
    }
    else if (win.count)
    {
        *out = win.queue[win.head];
        win.head = (win.head + 1) % 64;
        win.count--;
    }
    else
    {
        return false;
    }
    return true;
}

void register_surfaces(void)
{
    extern const nsfb_surface_rtns_t ram_rtns;
    static const nsfb_surface_rtns_t client =
        {.initialise = initialise, .finalise = finalise, .geometry = geometry, .input = input, .update = update};
    _nsfb_register_surface(NSFB_SURFACE_RAM, &ram_rtns, "ram");
    _nsfb_register_surface(NSFB_SURFACE_NATIVE, &client, "native");
}
