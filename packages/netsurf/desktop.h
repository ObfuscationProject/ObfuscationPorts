// SPDX-License-Identifier: GPL-2.0-only
#pragma once
#include <stdbool.h>
#include <stddef.h>

void native_field(void* owner, bool secret, int x, int y, int height);
void native_copy(const char* text, size_t size);
const char* native_take(void);
void native_draw(int x, int y, int height, const char* text);
void native_address(void* widget, const char* text);
extern const char* native_delivery;
extern void* native_textarea;
extern bool native_password;
void native_title(const char* title);
void native_cursor(unsigned shape);
