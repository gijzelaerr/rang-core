# SPDX-License-Identifier: MIT
"""Issue #523 (research/results/malloc-523/README.md): the calibrate stage
tells glibc to keep large blocks on the heap (no mmap, no trim); its
spawned block child does the same; `RANG_MALLOC=0` keeps glibc's defaults;
a no-op off glibc."""

import os
import subprocess
import sys

import pytest
from rang import cal_chain, core, core_malloc
from rang import core_pipeline as pipe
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
        assert not core_malloc.enabled({"RANG_MALLOC": value})
    for env in ({}, {"RANG_MALLOC": "1"}, {"RANG_MALLOC": "on"}):
        assert core_malloc.enabled(env)
    libc = _Libc()
    monkeypatch.setattr(core_malloc, "_glibc", lambda: libc)
    assert core_malloc.tune("calibrate", env={"RANG_MALLOC": "0"}) is False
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
    (v,) = [v for v in core.ENVIRONMENT if v.name == "RANG_MALLOC"]
    assert v.kind == "speed" and v.reader == "python/rang/core_malloc.py"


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
    def stage(name, env=None):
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

    monkeypatch.setattr(cal_chain.core_malloc, "tune", lambda: seen.append(1))
    monkeypatch.setattr(cal_chain, "run", lambda *a, **k: {"tables": {}})
    cal_chain._block_main("x.ms", [], {}, {}, Queue(), False)
    assert seen == [] and out[-1][0] == "done"
    cal_chain._block_main("x.ms", [], {}, {}, Queue(), True)
    assert seen == [1] and out[-1][0] == "done"


GLIBC = sys.platform.startswith("linux") and core_malloc._glibc() is not None

PROBE = r"""
import os, sys
import numpy as np
from rang import core_malloc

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
    until the stage ends; with `RANG_MALLOC=0` glibc unmaps it at once."""
    env = dict(os.environ, RANG_MALLOC=switch)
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
