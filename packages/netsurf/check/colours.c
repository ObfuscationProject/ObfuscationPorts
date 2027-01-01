// SPDX-License-Identifier: GPL-2.0-only
// libnsfb needs bool before its public headers.
// clang-format off
#include <stdbool.h>
// clang-format on
#include <libnsfb.h>
#include <libnsfb_plot.h>
#include <stdint.h>
#include <stdio.h>

void register_surfaces(void);

// The native surface shares the registry with RAM. No frontend runs here.
void native_draw(int x, int y, int height, const char* text)
{
}

int main(void)
{
    register_surfaces();
    nsfb_t* fb = nsfb_new(NSFB_SURFACE_RAM);
    uint8_t* base;
    int stride;
    if (!fb || nsfb_set_geometry(fb, 8, 8, NSFB_FMT_XRGB8888) || nsfb_init(fb) || nsfb_get_buffer(fb, &base, &stride))
    {
        return 1;
    }
    nsfb_bbox_t area = {0, 0, 8, 8};
    if (!nsfb_plot_rectangle_fill(fb, &area, 0xff1357ac))
    {
        return 2;
    }
    uint32_t fill = *(uint32_t*)base;
    const nsfb_colour_t pixels[] = {0xff0000ff, 0xff00ff00, 0xffff0000};
    nsfb_bbox_t strip = {0, 1, 3, 2};
    if (!nsfb_plot_bitmap(fb, &strip, pixels, 3, 1, 3, true))
    {
        return 3;
    }
    uint32_t* row = (uint32_t*)(base + stride);
    printf("native XRGB fill=%08x R=%08x G=%08x B=%08x\n", fill, row[0], row[1], row[2]);
    bool mismatch = (fill & 0xffffff) != 0xac5713 || (row[0] & 0xffffff) != 0xff0000 || (row[1] & 0xffffff) != 0xff00
                    || (row[2] & 0xffffff) != 0xff;
    nsfb_free(fb);
    return mismatch ? 4 : 0;
}
