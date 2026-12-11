"""Does a reader on Windows ever fail to open `target` while another process
replaces it by rename (as the table writer replaces table.dat and the TSM
headers)? Reader opens with FILE_SHARE_READ|WRITE|DELETE (Rust's default).
usage: rename_race.py <dir> <seconds> <mode: movefile|posix>"""

import ctypes
import multiprocessing as mp
import os
import sys
import time
from ctypes import wintypes

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.restype = wintypes.HANDLE
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
INVALID = wintypes.HANDLE(-1).value


def reader(path, stop, out):
    errs, n = {}, 0
    while not stop.is_set():
        h = k32.CreateFileW(path, 0x80000000, 7, None, 3, 0x80, None)
        if h == INVALID:
            e = ctypes.get_last_error()
            errs[e] = errs.get(e, 0) + 1
        else:
            buf = ctypes.create_string_buffer(4096)
            got = wintypes.DWORD()
            k32.ReadFile(h, buf, 4096, ctypes.byref(got), None)
            k32.CloseHandle(h)
        n += 1
    out.put((n, errs))


def main():
    d, seconds = sys.argv[1], float(sys.argv[2])
    os.makedirs(d, exist_ok=True)
    target, tmp = os.path.join(d, "table.f3"), os.path.join(d, "table.f3_tmp")
    with open(target, "wb") as f:
        f.write(b"x" * 3000)
    ctx = mp.get_context("spawn")
    stop, out = ctx.Event(), ctx.Queue()
    ps = [ctx.Process(target=reader, args=(target, stop, out)) for _ in range(3)]
    for p in ps:
        p.start()
    time.sleep(2)
    t0, n, werr = time.time(), 0, 0
    while time.time() - t0 < seconds:
        with open(tmp, "wb") as f:
            f.write(b"y" * 3000)
        try:
            os.replace(tmp, target)
        except OSError:
            werr += 1
        n += 1
    stop.set()
    for _ in ps:
        print("reader", out.get())
    for p in ps:
        p.join()
    print("renames", n, "writer errors", werr)


if __name__ == "__main__":
    main()
