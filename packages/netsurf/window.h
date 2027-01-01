// SPDX-License-Identifier: MPL-2.0
// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this
// file, You can obtain one at https://mozilla.org/MPL/2.0/.
//
// The program's part of ok/uapi/window.h from ObfuscationKernel, with
// short names. The MPL lets it be combined with the GPL-2.0-only browser.
#pragma once
#include <stdint.h>

enum
{
    NW_UAPI_VERSION = 3,
    NW_ROLE_PROGRAM = 2,
    NW_KIND_TOPLEVEL = 1,
    NW_FORMAT_XRGB8888 = 1,
    NW_SET_TITLE = 1,
    NW_SET_APPLICATION = 2,
    NW_SET_LIMITS = 4,
    NW_SET_CURSOR = 16,
    NW_CURSOR_ARROW = 0,
    NW_CURSOR_TEXT = 1,
    NW_CURSOR_HAND = 2,
    NW_CURSOR_WAIT = 3,
    NW_CURSOR_MOVE = 5,
    NW_EVENT_CONFIGURE = 1,
    NW_EVENT_CLOSE = 2,
    NW_EVENT_BUFFER_RELEASED = 3,
    NW_EVENT_DESKTOP_ENDED = 5,
    NW_EVENT_FOCUS = 6,
    NW_EVENT_KEY = 7,
    NW_EVENT_BUTTON = 8,
    NW_EVENT_POINTER = 9,
    NW_EVENT_WHEEL = 10,
    NW_EVENT_SYNC_LOST = 11,
    NW_EVENT_FRAME = 13,
    NW_EVENT_TEXT_FIELD = 19,
    NW_EVENT_KEY_CONSUMED = 20,
    NW_EVENT_REPEAT_STOP = 21,
    NW_FIELD_BEGIN = 1,
    NW_FIELD_UPDATE = 2,
    NW_FIELD_END = 3,
    NW_FIELD_CHECK = 4,
    NW_KEY_FORWARD = 1,
    NW_KEY_CONSUME = 2,
    NW_KEY_DISPATCHED = 3,
    NW_MODIFIER_SHIFT = 1,
    NW_MODIFIER_CONTROL = 2,
    NW_MODIFIER_CAPS_LOCK = 16,
    NW_MODIFIER_NUM_LOCK = 32,
    NW_IOC_CONNECT = 0x6f570001,
    NW_IOC_CREATE_WINDOW = 0x6f570005,
    NW_IOC_DESTROY_WINDOW = 0x6f570006,
    NW_IOC_SET_WINDOW = 0x6f570007,
    NW_IOC_CREATE_BUFFER = 0x6f570008,
    NW_IOC_DESTROY_BUFFER = 0x6f570009,
    NW_IOC_PRESENT = 0x6f57000a,
    NW_IOC_SET_CLIPBOARD = 0x6f57000f,
    NW_IOC_GET_CLIPBOARD = 0x6f570010,
    NW_IOC_SET_TEXT_FIELD = 0x6f57001a,
    NW_IOC_RETURN_KEY = 0x6f57001b,
    NW_IOC_GET_BUDGET = 0x6f57001e
};

struct nw_connect
{
    uint32_t size, version, role, desktop, reserved[4];
};

struct nw_create
{
    uint32_t size, kind, parent, width, height;
    int32_t x, y;
    uint32_t window, flags, serial;
    uint64_t field;
};

struct nw_set
{
    uint32_t size, window, fields, state;
    uint32_t minimum_width, minimum_height, maximum_width, maximum_height, cursor, reserved[3];
    char title[256], application[256];
};

struct nw_budget
{
    uint32_t size, max_pixels, available_pixels, pair_pixels, service_pixels;
};

struct nw_buffer
{
    uint32_t size, window, width, height, format, flags, buffer, pitch;
    uint64_t length, offset;
};

struct nw_rectangle
{
    uint32_t x, y, width, height;
};

struct nw_present
{
    uint32_t size, window, buffer, serial, damage_count, reserved[3];
    struct nw_rectangle damage[16];
};

struct nw_event
{
    uint32_t size, type, window, serial;
    int32_t values[4];
    uint32_t modifiers, milliseconds, flags, token;
    uint64_t field;
};

struct nw_clipboard
{
    uint32_t size, serial, length, item;
    uint64_t data;
    uint32_t reserved[2];
    char type[64];
};

struct nw_text_field
{
    uint32_t size, window;
    uint64_t field;
    uint32_t action, peer_pid;
    struct nw_rectangle caret;
};

struct nw_return_key
{
    uint32_t size, serial;
    uint64_t field;
    uint32_t action, reserved;
};
