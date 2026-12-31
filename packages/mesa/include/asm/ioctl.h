#pragma once
#include <sys/ioctl.h>

#define _IOC_NR(request) ((request) & 0xff)
