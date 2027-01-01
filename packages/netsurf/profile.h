// SPDX-License-Identifier: GPL-2.0-only
#include <errno.h>
#include <sys/stat.h>

extern void register_surfaces(void);

static bool user_profile(void)
{
    const char* home = getenv("HOME");
    char directory[PATH_MAX], cookies[PATH_MAX], cache[PATH_MAX];
    if (!home || home[0] != '/' || strlen(home) + sizeof("/.netsurf/Cookies") > PATH_MAX)
    {
        return false;
    }
    umask(0077);
    snprintf(directory, sizeof(directory), "%s/.netsurf", home);
    if (mkdir(directory, 0700) && errno != EEXIST)
    {
        return false;
    }
    snprintf(cookies, sizeof(cookies), "%s/.netsurf/Cookies", home);
    snprintf(cache, sizeof(cache), "%s/.netsurf/Cache", home);
    nsoption_set_charp(cookie_file, strdup(cookies));
    nsoption_set_charp(cookie_jar, strdup(cookies));
    nsoption_set_charp(disc_cache_path, strdup(cache));
    nsoption_set_int(memory_cache_size, 12 * 1024 * 1024);
    nsoption_set_uint(disc_cache_size, 4 * 1024 * 1024);
    return nsoption_charp(cookie_file) && nsoption_charp(cookie_jar) && nsoption_charp(disc_cache_path);
}
