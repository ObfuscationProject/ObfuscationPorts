// SPDX-License-Identifier: GPL-2.0-only
#include <string.h>
#include <strings.h>

static const struct element_type_map wordlist[] = {
#include "elements.inc"
};

static const struct element_type_map* hubbub_element_type_generated_lookup(const char* tag, size_t length)
{
    size_t left = 0, right = sizeof(wordlist) / sizeof(wordlist[0]);
    while (left < right)
    {
        size_t mid = left + (right - left) / 2;
        const char* name = wordlist[mid].name;
        size_t size = strlen(name);
        int order = strncasecmp(tag, name, size < length ? size : length);
        if (!order && size == length)
        {
            return &wordlist[mid];
        }
        if (order < 0 || (!order && length < size))
        {
            right = mid;
        }
        else
        {
            left = mid + 1;
        }
    }
    return NULL;
}
