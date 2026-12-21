# SPDX-License-Identifier: MIT
"""Issue #523 (research/results/malloc-523/README.md): the calibrate stage
tells glibc to keep large blocks on the heap (no mmap, no trim); its
spawned block child does the same; `SNEL_MALLOC=0` keeps glibc's defaults;
a no-op off glibc."""

import os
import subprocess
import sys

import pytest
from snel import cal_chain, core, core_malloc
from snel import core_pipeline as pipe
from test_run_hygiene import harness  # noqa: F401 - the fixture


@pytest.fixture
def fresh(monkeypatch):
    monkeypatch.setattr(core_malloc, "_applied", False)


class _Libc:
    def __init__(self, result=1):
        self.calls, self.result = [], result

    def mallopt(self, param, value):
        self.calls.append((param, value))
        return self.result

    def malloc_trim(self, pad):
        self.calls.append(("trim", pad))
        return 1


def test_the_switch(fresh, monkeypatch):
    for value in ("0", "off", "False", " no "):
        assert not core_malloc.enabled({"SNEL_MALLOC": value})
    for env in ({}, {"SNEL_MALLOC": "1"}, {"SNEL_MALLOC": "on"}):
        assert core_malloc.enabled(env)
    libc = _Libc()
    monkeypatch.setattr(core_malloc, "_glibc", lambda: libc)
    assert core_malloc.tune("calibrate", env={"SNEL_MALLOC": "0"}) is False
    assert libc.calls == [] and not core_malloc.applied()


def test_only_the_listed_stages(fresh, monkeypatch):
    libc = _Libc()
    monkeypatch.setattr(core_malloc, "_glibc", lambda: libc)
    for stage in ("flag", "apply", "image", "selfcal"):
        assert core_malloc.tune(stage, env={}) is False
    assert libc.calls == []
    assert core_malloc.tune("calibrate", env={}) is True
    assert libc.calls == [
        (core_malloc.M_MMAP_MAX, 0),
        (core_malloc.M_TRIM_THRESHOLD, -1),
    ]
    assert core_malloc.applied()
    assert core_malloc.tune("calibrate", env={}) is True  # once per process
    assert len(libc.calls) == 2


def test_a_refused_option_is_not_applied(fresh, monkeypatch):
    monkeypatch.setattr(core_malloc, "_glibc", lambda: _Libc(result=0))
    assert core_malloc.tune("calibrate", env={}) is False
    assert not core_malloc.applied()


def test_a_no_op_off_linux(fresh, monkeypatch):
    monkeypatch.setattr(core_malloc.sys, "platform", "win32")
    assert core_malloc._glibc() is None
    assert core_malloc.tune("calibrate", env={}) is False


def test_the_variable_is_registered():
    (v,) = [v for v in core.ENVIRONMENT if v.name == "SNEL_MALLOC"]
    assert v.kind == "speed" and v.reader == "python/snel/core_malloc.py"


def test_a_stage_puts_the_defaults_back_after_it(fresh, monkeypatch):
    libc = _Libc()
    monkeypatch.setattr(core_malloc, "_glibc", lambda: libc)
    with core_malloc.stage("flag", env={}) as on:
        assert not on
    assert libc.calls == []
    with pytest.raises(RuntimeError), core_malloc.stage("calibrate", env={}) as on:
        assert on and core_malloc.applied()
        raise RuntimeError("the stage failed")
    assert not core_malloc.applied()
    assert libc.calls[2:] == [
        (core_malloc.M_MMAP_MAX, core_malloc.DEFAULT_MMAP_MAX),
        (core_malloc.M_TRIM_THRESHOLD, core_malloc.DEFAULT_TRIM_THRESHOLD),
        ("trim", 0),
    ]
    assert core_malloc.restore() is False  # nothing set any more


def test_execute_runs_each_stage_inside_its_malloc_context(harness, monkeypatch):  # noqa: F811
    import contextlib

    seen = []

    @contextlib.contextmanager
    def stage(name, env=None, limit_bytes=None):
        assert limit_bytes > 0  # the stage's data.memory_limit_gb
        seen.append(("enter", name))
        yield False
        seen.append(("exit", name))

    monkeypatch.setattr(pipe.core_malloc, "stage", stage)
    ran, _ = harness()
    assert ran == ["flag", "image"]
    assert seen == [
        ("enter", "flag"),
        ("exit", "flag"),
        ("enter", "image"),
        ("exit", "image"),
    ]


def test_the_block_child_follows_the_parent(monkeypatch):
    seen, out = [], []

    class Queue:
        put = out.append

    monkeypatch.setattr(cal_chain.core_malloc, "tune", lambda **k: seen.append(k))
    monkeypatch.setattr(cal_chain, "run", lambda *a, **k: {"tables": {}})
    cal_chain._block_main("x.ms", [], {}, {}, Queue(), None)
    assert seen == [] and out[-1][0] == "done"
    given = {"limit_bytes": 3 << 30, "root": 1234}
    cal_chain._block_main("x.ms", [], {}, {}, Queue(), given)
    assert seen == [given] and out[-1][0] == "done"


def test_the_child_inherits_the_limit_and_the_tree(fresh, monkeypatch):
    libc = _Libc()
    monkeypatch.setattr(core_malloc, "_glibc", lambda: libc)
    monkeypatch.setattr(core_malloc, "tree_rss", lambda root: 0)
    assert core_malloc.inherit() is None
    with core_malloc.stage("calibrate", env={}, limit_bytes=3 << 30):
        got = core_malloc.inherit()
        assert got["root"] == os.getpid()
        assert abs(got["limit_bytes"] - (3 << 30)) < 1
    assert core_malloc.watchdog() is None  # stopped with the stage


def test_the_watchdog_trims_above_the_target_only(monkeypatch):
    import time

    libc = _Libc()
    level = [100]
    monkeypatch.setattr(core_malloc, "tree_rss", lambda root: level[0])
    w = core_malloc._Watchdog(libc, 1, 150, interval=0.01, backoff=0.01)
    w.start()
    time.sleep(0.1)
    assert w.trims == 0
    level[0] = 200
    time.sleep(0.1)
    w.stop()
    assert w.trims > 0 and w.peak == 200
    assert all(c == ("trim", 0) for c in libc.calls)


def test_tree_rss_counts_children():
    if not os.path.exists(f"/proc/{os.getpid()}/task/{os.getpid()}/children"):
        pytest.skip("the kernel does not list children")
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
    try:
        import time

        time.sleep(0.3)
        assert core_malloc.tree_rss(os.getpid()) > core_malloc._rss(os.getpid())
    finally:
        child.kill()
        child.wait()


GLIBC = sys.platform.startswith("linux") and core_malloc._glibc() is not None

PROBE = r"""
import os, sys
import numpy as np
from snel import core_malloc

def rss():
    with open("/proc/self/statm") as f:
        return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")

with core_malloc.stage("calibrate") as tuned:
    a = np.ones(64 << 20)  # 512 MB, touched
    held = rss()
    del a
    kept = rss()
print(tuned, round((held - kept) / 2**20), round((held - rss()) / 2**20))
"""


@pytest.mark.skipif(not GLIBC, reason="glibc on Linux only")
@pytest.mark.parametrize("switch", ["1", "0"])
def test_glibc_keeps_a_freed_block_resident(switch):
    """With the settings a freed 512 MB array stays in the heap (resident)
    until the stage ends; with `SNEL_MALLOC=0` glibc unmaps it at once."""
    env = dict(os.environ, SNEL_MALLOC=switch)
    out = subprocess.run(
        [sys.executable, "-c", PROBE],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    tuned, released_mb, after_mb = out[0] == "True", int(out[1]), int(out[2])
    if switch == "1":
        assert tuned and released_mb < 16
    else:
        assert not tuned and released_mb > 400
    assert after_mb > 400


BUDGET = r"""
import os, sys, time
import numpy as np
from snel import core_malloc

def rss():
    with open("/proc/self/statm") as f:
        return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")

limit, held = int(sys.argv[1]) << 20, int(sys.argv[2])
target = core_malloc.TARGET_SHARE * limit
with core_malloc.stage("calibrate", limit_bytes=limit) as tuned:
    over, settled, pins = 0, 0, []
    # Each block is freed with a small array left above it, so freed pages
    # pile up, as in the calibrate chain's chunk loop (live data stays at one
    # block and the pins).
    for size in (60, 70, 80, 90, 100, 110):  # MiB
        a = np.ones(size << 17)
        pins.append(np.ones(1 << 14))
        over = max(over, rss() - target - (size << 20))
        if size == held:
            time.sleep(0.3)  # the watchdog samples while the block is live
        del a
        # Freed pages above the target go at the next sample; 5 s is for a
        # loaded host and for the back-off (2 s).
        end = time.monotonic() + 5
        while rss() > target and time.monotonic() < end:
            time.sleep(0.02)
        time.sleep(0.12)
        settled = max(settled, rss())
    w = core_malloc.watchdog()
    trims = w.trims if w else -1
print(tuned, round(settled / 2**20), round(over / 2**20), trims)
"""


@pytest.mark.parametrize("held", [0, 70])
@pytest.mark.skipif(not GLIBC, reason="glibc on Linux only")
def test_the_watchdog_keeps_the_process_near_its_limit(held):
    """Issue #523, first hand-back: freed blocks stayed resident past
    `data.memory_limit_gb`. With a limit just above the live data the
    watchdog trims and the process stays near it."""
    base = subprocess.run(
        [
            sys.executable,
            "-c",
            "import numpy, snel.core_malloc; print(open('/proc/self/statm').read().split()[1])",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    base_mb = int(base.stdout) * os.sysconf("SC_PAGE_SIZE") / 2**20
    limit_mb = int(base_mb + 130)  # live peak is base + 110 MiB
    out = subprocess.run(
        [sys.executable, "-c", BUDGET, str(limit_mb), str(held)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    tuned, settled_mb, over_mb, trims = out[0] == "True", *map(int, out[1:])
    assert tuned and trims >= 1
    # What core_malloc documents: freed pages above the target are given back,
    # and the process passes the target by at most what it allocates between two
    # samples, here one block. The peak itself depends on where the samples fall
    # (#604): a trim while the 70 MiB block is live leaves its pages behind.
    got = (settled_mb, over_mb, limit_mb, trims)
    assert settled_mb <= core_malloc.TARGET_SHARE * limit_mb + 1, got
    assert over_mb <= 5, got
