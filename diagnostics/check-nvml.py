#!/usr/bin/env python3
"""Read physical GPU identifiers and active compute-process counts through NVML."""

import ctypes as c

lib = c.CDLL("libnvidia-ml.so.1")


def check(rc):
    if rc:
        raise RuntimeError("NVML error %d" % rc)


check(lib.nvmlInit_v2())
try:
    count = c.c_uint()
    check(lib.nvmlDeviceGetCount_v2(c.byref(count)))
    if not count.value:
        raise RuntimeError("No GPU detected")
    busy = False
    for index in range(count.value):
        dev = c.c_void_p()
        check(lib.nvmlDeviceGetHandleByIndex_v2(index, c.byref(dev)))
        uid = c.create_string_buffer(96)
        check(lib.nvmlDeviceGetUUID(dev, uid, len(uid)))
        processes = c.c_uint()
        rc = lib.nvmlDeviceGetComputeRunningProcesses_v2(c.byref(dev), c.byref(processes), None)
        if rc != 7:  # NVML_ERROR_INSUFFICIENT_SIZE when compute processes exist.
            check(rc)
        active = bool(processes.value or rc)
        busy |= active
        print(index, uid.value.decode(), "compute_active", active)
    if busy:
        raise SystemExit(2)
finally:
    check(lib.nvmlShutdown())
