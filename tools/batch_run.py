# SPDX-License-Identifier: MIT
"""The batch run: `main`'s defaults against the options waiting in
research/batch-list.yaml, full size (AGENTS.md, Claims; the rule is
research/batch-run.md).

    python tools/batch_run.py plan  --set SET.yaml [--list LIST.yaml]
    python tools/batch_run.py run   --set SET.yaml --root ROOT [--list LIST.yaml]
        [--entry NAME] [--only-defaults] [--jobs N] [--singletons 6]
        [--previous OLD/batch.json] [--status FILE] [--keep-ms] [--no-lock]
        [--no-share] [--hash-ms]
    python tools/batch_run.py drift OLD/batch.json NEW/batch.json --entry NAME
        [--repo DIR] [--mark COMMIT=same|changed ...]
    python tools/batch_run.py same ROOT_A/hashes.json ROOT_B/hashes.json

The set (a YAML file on the host) lists the entries the options are read on:

    entries:
      - name: eso137-l
        ms: ~/rang-data/.../x.ms         # copied per arm, never run in place
        config: eso137.yaml              # relative to the set file
        files: [strategy.yaml]           # copied beside each arm's config
        stages: [flag, calibrate, apply, image, selfcal]
        set: {data.threads: 8}           # the entry's own overrides
        image: selfcal/<field>/final/image   # final image prefix in the run directory
        score: image-terms               # or a1-truth (with seed: N), or none
        radii: [12, 25, 10, 55]          # optional, arcmin (tools/image_terms.py)
        slots: 8
        mem: 48

The list holds the waiting options (research/batch-list.md gives the fields):
`id`, `stage`, `set` (dotted configuration keys) and `append` (list keys).

`run`, per entry: the arms `defaults` and `all`, each the whole chain on its
own copy of the MS in ROOT/<entry>/<arm>/, under holds of the heavy lock
(`nice -n 19 ionice -c3` on Linux). `all` worse: bisect by halves, then
`rest`. `all` not worse: one arm per option (at most `--singletons`), for the
option's own reading. An arm with an `arm.json` is not run again. Writes
ROOT/batch.json (commit, per entry the arms' readings, numbers and flagged
fraction, the culprits, what was shared, and the hashes of the `defaults` run
directory), ROOT/hashes.json (every arm's output hashes) and prints the rows
for the list's log. `--previous` reads `main`'s drift against an earlier
batch.json; `drift` keeps the bisect over the commits between two runs.

Shared stages (research/batch-run.md section 8): the stages two arms agree on,
by `snel.core_config.stage_hash` of every stage up to there, run once, in
ROOT/<entry>/shared/<stage>-<key>/ (MS, flag versions and run directory); each
arm copies that state and runs the rest. Checkpoints are kept only before a
stage that an option of the list changes, and are deleted when the entry is
done. `--no-share` runs every arm alone; `same` compares the hashes.json of
two roots, which is how sharing is checked to give each arm the bytes it makes
alone (`--hash-ms` adds the files of each arm's final MS and flag versions).

The runner reads harm only (`worse`, `changed`, `not worse`): a claim is read
on the option's own arm by its note's rule. It uses the Python it runs under
for the stages, so run it from the venv of the commit under test.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import copy
import datetime
import hashlib
import importlib.util
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LIST = REPO / "research" / "batch-list.yaml"
SCORERS = ("image-terms", "a1-truth", "none")
STAGES = ("flag", "calibrate", "apply", "image", "selfcal")
THREAD_VARS = (
    "RAYON_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
)
# research/batch-run.md section 3 (a1-truth: eval-ladder.md section 7)
A1_LIMITS = {"E": 0.02, "B": 0.005}
STATUS_LOCK = threading.Lock()
STAGE_COMMAND = [sys.executable, "-m", "snel.core_cli"]
FLAG_CHUNK_BYTES = 1 << 30  # of FLAG cells per read of `flagged_fraction`


def tool(name):
    """A sibling script of tools/ as a module."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(f"{name}.py")
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_yaml(path):
    import yaml

    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def write_json(path, value):
    text = json.dumps(value, indent=1) + "\n"
    Path(path).write_text(text, encoding="utf-8", newline="\n")


# ---- the list ---------------------------------------------------------------


def load_options(path):
    """The waiting options of a list file, checked."""
    options = load_yaml(path).get("options") or []
    seen = set()
    for option in options:
        ident = option.get("id")
        if not ident or not isinstance(ident, str) or ident in seen:
            raise SystemExit(f"{path}: an option needs a unique id (got {ident!r})")
        if (
            ident in ("defaults", "all", "rest")
            or not ident.replace("-", "").replace("_", "").isalnum()
        ):
            raise SystemExit(f"{path}: {ident!r} is not a usable id")
        seen.add(ident)
        if option.get("stage") not in STAGES:
            raise SystemExit(
                f"{path}: {ident}: stage must be one of {', '.join(STAGES)}"
            )
        if not (option.get("set") or option.get("append")):
            raise SystemExit(f"{path}: {ident}: needs `set` or `append`")
        for key, value in (option.get("append") or {}).items():
            if not isinstance(value, list):
                raise SystemExit(f"{path}: {ident}: append.{key} must be a list")
    return options


def conflicts(options):
    """(id, id, key) for every pair that cannot both be on: one key set to
    two values, or set by one and appended to by the other."""
    found = []
    for i, a in enumerate(options):
        for b in options[i + 1 :]:
            a_set, b_set = a.get("set") or {}, b.get("set") or {}
            for key in sorted(set(a_set) & set(b_set)):
                if a_set[key] != b_set[key]:
                    found.append((a["id"], b["id"], key))
            mixed = (set(a_set) & set(b.get("append") or {})) | (
                set(b_set) & set(a.get("append") or {})
            )
            found.extend((a["id"], b["id"], key) for key in sorted(mixed))
    return found


def get_dotted(config, key):
    node = config
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def set_dotted(config, key, value):
    node = config
    parts = key.split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def apply_options(config, options):
    """A copy of `config` with the options on, in list order."""
    config = copy.deepcopy(config)
    for option in options:
        for key, value in (option.get("set") or {}).items():
            set_dotted(config, key, copy.deepcopy(value))
        for key, value in (option.get("append") or {}).items():
            set_dotted(config, key, [*(get_dotted(config, key) or []), *value])
    return config


def arm_name(ids, all_ids):
    ids = tuple(ids)
    if not ids:
        return "defaults"
    if ids == tuple(all_ids):
        return "all"
    if len(ids) == 1:
        return f"on-{ids[0]}"
    return "on-" + hashlib.sha256("+".join(ids).encode()).hexdigest()[:8]


def bisect(ids, worse_many):
    """The culprits of a group that reads worse: `worse_many(groups)` gives a
    bool per group (tuples of ids). A group whose halves both read not worse
    is returned whole (an interaction)."""
    ids = tuple(ids)
    if len(ids) == 1:
        return [ids]
    half = (len(ids) + 1) // 2
    halves = [ids[:half], ids[half:]]
    flags = worse_many(halves)
    if not any(flags):
        return [ids]
    found = []
    for group, flag in zip(halves, flags, strict=True):
        if flag:
            found.extend(bisect(group, worse_many))
    return found


# ---- the set ----------------------------------------------------------------


def load_set(path, only=None):
    path = Path(path).resolve()
    entries = load_yaml(path).get("entries") or []
    out = []
    for entry in entries:
        entry = dict(entry)
        name = entry.get("name")
        if not name:
            raise SystemExit(f"{path}: an entry needs a name")
        if only and name not in only:
            continue
        for key in ("ms", "config", "stages", "image"):
            if key not in entry:
                raise SystemExit(f"{path}: {name}: needs `{key}`")
        if entry.setdefault("score", "image-terms") not in SCORERS:
            raise SystemExit(
                f"{path}: {name}: score must be one of {', '.join(SCORERS)}"
            )
        entry["ms"] = str(Path(os.path.expanduser(str(entry["ms"]))))
        entry["config"] = str(
            (path.parent / os.path.expanduser(entry["config"])).resolve()
        )
        entry["files"] = [
            str((path.parent / os.path.expanduser(f)).resolve())
            for f in entry.get("files") or []
        ]
        entry.setdefault("slots", 8)
        entry.setdefault("mem", 48)
        out.append(entry)
    if not out:
        raise SystemExit(
            f"{path}: no entry" + (f" named {', '.join(only)}" if only else "")
        )
    return out


def tree_bytes(path):
    return sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file())


def free_bytes(root):
    """Bytes this user may still write under `root`: the file system's free
    space, or what is left of a user quota when `quota` reports less (on
    nash df misleads)."""
    free = shutil.disk_usage(root).free
    if platform.system() == "Linux" and shutil.which("quota"):
        try:
            text = subprocess.run(
                ["quota", "-w", "-u"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            ).stdout
            for line in text.splitlines():
                parts = line.replace("*", "").split()
                if (
                    len(parts) >= 4
                    and parts[1].isdigit()
                    and parts[3].isdigit()
                    and int(parts[3])
                ):
                    free = min(free, (int(parts[3]) - int(parts[1])) * 1024)
        except (OSError, subprocess.SubprocessError):
            pass
    return free


def describe(folder):
    out = subprocess.run(
        ["git", "-C", str(folder), "describe", "--always", "--dirty", "--abbrev=12"],
        capture_output=True,
        text=True,
        check=False,
    )
    return out.stdout.strip() or None


def build_of(python):
    """(snelkat version, the commit of the checkout snelkat is imported from)."""
    code = "import snel, pathlib; print(snel.__version__); print(pathlib.Path(snel.__file__).resolve())"
    out = subprocess.run(
        [python, "-c", code], capture_output=True, text=True, check=False
    )
    lines = out.stdout.split("\n")
    if out.returncode or len(lines) < 2:
        raise SystemExit(f"{python} cannot import snel: {out.stderr.strip()[-300:]}")
    commit = None
    for parent in Path(lines[1]).parents:
        if (parent / ".git").exists():
            commit = describe(parent)
            break
    return lines[0], commit


# ---- one arm ----------------------------------------------------------------


def writable(path):
    """Give the owner write access to a tree (a fixture's MS is read-only,
    and so is a copy of it)."""
    for folder, dirs, files in os.walk(path):
        for name in dirs + files:
            item = os.path.join(folder, name)
            os.chmod(item, os.stat(item).st_mode | stat.S_IWUSR)
    os.chmod(path, os.stat(path).st_mode | stat.S_IWUSR)


def remove_tree(path):
    if Path(path).exists():
        writable(path)
        shutil.rmtree(path)


def state_paths(folder, ms_name):
    """What a chain's state is made of in an arm's or a checkpoint's folder:
    the MS, its flag versions and its run directory."""
    ms = Path(folder) / ms_name
    return (
        ms,
        ms.with_name(ms.name + ".flagversions"),
        ms.with_name(ms.name + ".snel-run"),
    )


RELOCATED = (".json", ".yaml", ".yml", ".txt")


def relocate(roots, old, new):
    """Write the folder `old` as `new` in the text files under `roots`, so a
    state copied from a checkpoint names the folder it is in, as a state
    made there does (the run directory is bound to its MS by path, and
    selfcal reuses the image stage's images only when their recorded
    command names this MS). A report that records the SHA-256 of a file
    rewritten here (image's summary, of each image report) gets the file's
    new digest, and so on for the reports that record that one: snelkat checks
    those digests before it reuses a product. Returns the files changed."""
    old, new = Path(old), Path(new)
    pairs = {
        str(old).encode(): str(new).encode(),
        old.as_posix().encode(): new.as_posix().encode(),
        json.dumps(str(old))[1:-1].encode(): json.dumps(str(new))[1:-1].encode(),
    }
    files = [
        path
        for root in roots
        for path in sorted(Path(root).rglob("*"))
        if path.is_file() and path.suffix in RELOCATED
    ]
    digest = {}  # of each changed file as the others last knew it
    for _ in range(16):
        written = {}
        for path in files:
            data = path.read_bytes()
            fresh = data
            for a, b in pairs.items():
                fresh = fresh.replace(a, b)
            if fresh != data:
                digest.setdefault(path, hashlib.sha256(data).hexdigest())
                path.write_bytes(fresh)
                written[path] = hashlib.sha256(fresh).hexdigest()
        pairs = {
            digest[path].encode(): now.encode()
            for path, now in written.items()
            if digest[path] != now
        }
        digest.update(written)
        if not pairs:
            break
    else:
        raise RuntimeError(f"{new}: recorded digests did not settle")
    return [str(path) for path in digest]


def flagged_fraction(ms, chunk=FLAG_CHUNK_BYTES):
    """The flagged fraction of the MS's visibilities (FLAG, with FLAG_ROW's
    rows counted whole), in all and per field, read in row chunks."""
    import numpy as np
    from snel import core_ms

    ms = Path(ms)
    with core_ms.open_table(str(ms / "FIELD")) as t:
        names = [str(n) for n in t.getcol("NAME")]
    flagged, cells = np.zeros(len(names)), np.zeros(len(names))
    with core_ms.open_table(str(ms)) as t:
        step, at = None, 0
        while at < t.nrows:
            n = min(step or 1, t.nrows - at)
            flag = t.getcol("FLAG", at, n).astype(bool)
            if step is None:
                step = max(1, chunk // max(1, flag[0].size))
            flag |= t.getcol("FLAG_ROW", at, n).astype(bool)[:, None, None]
            field = t.getcol("FIELD_ID", at, n)
            per_row = flag.reshape(n, -1)
            flagged += np.bincount(
                field, weights=per_row.sum(axis=1), minlength=len(names)
            )[: len(names)]
            cells += np.bincount(field, minlength=len(names))[: len(names)] * float(
                per_row.shape[1]
            )
            at += n
    return {
        "all": float(flagged.sum() / cells.sum()) if cells.sum() else None,
        "fields": {
            name: float(flagged[i] / cells[i])
            for i, name in enumerate(names)
            if cells[i]
        },
    }


def ms_hashes(ms, folder):
    """SHA-256 of every file of the MS and of its flag versions, as
    tools/dev_bench.py hashes them (`--hash-ms`)."""
    bench = tool("dev_bench")
    hashes = {f"ms/{k}": v for k, v in bench.tree_hashes(Path(ms)).items()}
    versions = bench.flagversion_hashes(Path(ms), str(folder))
    hashes.update({f"flagversions/{k}": v for k, v in versions.items()})
    return hashes


def run_arm(folder):
    """Run the stages of FOLDER/plan.json there: an arm (writes
    FOLDER/arm.json) or a checkpoint that arms share (FOLDER/node.json,
    its MS kept). The state the stages start from is the entry's MS, or the
    checkpoint `from` (MS, flag versions and run directory, copied, with the
    checkpoint's folder rewritten as this one)."""
    import yaml

    folder = Path(folder)
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    entry, options = plan["entry"], plan["options"]
    node = plan.get("node")
    record = {"key": plan["key"], "options": [o["id"] for o in options]}
    record["node" if node else "arm"] = node or plan["arm"]
    record["stages"], started = dict(plan.get("shared") or {}), time.time()
    source = Path(entry["ms"])
    state = state_paths(folder, source.name)
    ms, versions, run_dir = state
    for stale in state:
        remove_tree(stale)
    began = time.perf_counter()
    if plan.get("from"):
        for old, mine in zip(
            state_paths(plan["from"], source.name), state, strict=True
        ):
            if old.exists():
                shutil.copytree(old, mine)
        relocate([run_dir, versions], plan["from"], folder)
    else:
        shutil.copytree(source, ms)
        writable(ms)
    record["copy_seconds"] = time.perf_counter() - began
    config = load_yaml(entry["config"])
    for key, value in (entry.get("set") or {}).items():
        set_dotted(config, key, copy.deepcopy(value))
    config = apply_options(config, options)
    config_path = folder / "config.yaml"
    config_path.write_text(
        yaml.safe_dump(config, sort_keys=False), encoding="utf-8", newline="\n"
    )
    for extra in entry["files"]:
        shutil.copy(extra, folder / Path(extra).name)
    env = dict(os.environ)
    for var in THREAD_VARS:
        env[var] = str(entry["slots"])
    for stage in plan.get("stages", entry["stages"]):
        cmd = [*STAGE_COMMAND, stage, str(config_path), str(ms)]
        began = time.perf_counter()
        with open(folder / f"{stage}.log", "w", encoding="utf-8") as log:
            rc = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT, env=env)
        record["stages"][stage] = {"exit": rc, "seconds": time.perf_counter() - began}
        if rc:
            record["failed"] = f"{stage} exited {rc}"
            break
    if "failed" not in record and not node:
        record["hashes"] = stage_hashes(run_dir, entry["stages"], folder)
        if entry["score"] == "a1-truth":
            record["weights"] = [
                float(w) for w in tool("scorecard").channel_weights(ms)
            ]
        began = time.perf_counter()
        try:
            record["flagged"] = flagged_fraction(ms)
        except Exception as exc:  # noqa: BLE001 (reported, never read)
            record["flagged"] = {"all": None, "error": f"{type(exc).__name__}: {exc}"}
        record["flagged"]["seconds"] = time.perf_counter() - began
        if plan.get("hash_ms"):
            record["ms_hashes"] = ms_hashes(ms, folder)
    if not node and not plan.get("keep_ms"):
        remove_tree(ms)
        remove_tree(versions)
    record["seconds"] = time.time() - started
    write_json(folder / ("node.json" if node else "arm.json"), record)
    return 1 if "failed" in record else 0


def stage_hashes(run_dir, stages, folder):
    """SHA-256 of every file the stages wrote in the run directory, as
    tools/dev_bench.py hashes them: logs left out, JSON without its times,
    hosts and versions and with the arm's folder written as `<out>`. The
    receipts (time-stamped names) and the resolved configuration (paths)
    are outside the stage directories and are not hashed."""
    bench, hashes = tool("dev_bench"), {}
    outs = {str(folder), Path(folder).as_posix()}
    for stage in stages:
        for name, digest in bench.tree_hashes(Path(run_dir) / stage).items():
            path = Path(run_dir) / stage / name
            if path.suffix == ".json":
                text = path.read_text(encoding="utf-8", errors="replace")
                for out in outs:
                    text = text.replace(out, "<out>").replace(
                        json.dumps(out)[1:-1], "<out>"
                    )
                try:
                    stable = bench._stable(json.loads(text))
                    digest = hashlib.sha256(
                        json.dumps(stable, sort_keys=True).encode()
                    ).hexdigest()
                except ValueError:
                    pass
            hashes[f"{stage}/{name}"] = digest
    return hashes


def prefix_of(root, entry, arm):
    ms = Path(entry["ms"]).name
    return Path(root) / entry["name"] / arm / f"{ms}.snel-run" / entry["image"]


def a1_score(entry, prefix, weights, sigma_ref=None):
    card = tool("scorecard")
    design = card.design_of(entry["seed"])
    import numpy as np
    from snel import simtruth

    truth = {"target_components": simtruth.target_sky(design)}
    return card.image_score(
        prefix.parent,
        prefix.name,
        truth,
        np.array(design.freq),
        np.array(weights),
        sigma_ref,
    )


def read_arm(root, entry, arm, record, base_arm, base_record):
    """The reading of an arm against the base arm (batch-run.md section 3)."""
    if "failed" in record:
        return {"reading": "worse", "why": record["failed"]}
    score = entry["score"]
    if score == "none":
        return {"reading": "not read"}
    prefix, base_prefix = prefix_of(root, entry, arm), prefix_of(root, entry, base_arm)
    if score == "a1-truth":
        base = a1_score(entry, base_prefix, base_record["weights"])
        mine = a1_score(entry, prefix, record["weights"], base["residual_sigma"])
        diff = {"E": mine["E"] / base["E"] - 1, "B": mine["B"] - base["B"]}
        worse = any(diff[k] > A1_LIMITS[k] for k in diff)
        return {
            "reading": "worse" if worse else "not worse",
            "differences": diff,
            "numbers": mine,
        }
    terms = tool("image_terms")
    radii = tuple(entry.get("radii") or terms.RADII)
    _, mine, compared = terms.read(base_prefix, prefix, radii)
    return {"reading": compared["batch"], "ratios": compared["ratios"], "numbers": mine}


# ---- the run ----------------------------------------------------------------


def stage_keys(config, stages):
    """`snel.core_config.stage_hash` of each stage for a configuration (as
    read from YAML): what snelkat itself takes a stage's result to depend on."""
    from snel import core_config

    resolved = core_config.validate(copy.deepcopy(config), list(stages))
    return [core_config.stage_hash(resolved, stage) for stage in stages]


def chain_keys(base, keys):
    """One key per stage for the state after it: the base (entry and build)
    and the stage hashes up to and including that stage. `image`'s own hash
    does not hold `calibrate`'s settings; its place in the chain does."""
    digest, chain = hashlib.sha256(base.encode()), []
    for key in keys:
        digest.update(key.encode())
        chain.append(digest.copy().hexdigest())
    return chain


def first_difference(keys, base_keys):
    """Index of the first stage whose hash differs, or None."""
    for index, (a, b) in enumerate(zip(keys, base_keys, strict=True)):
        if a != b:
            return index
    return None


class Run:
    """The arms of one entry, run once each and read against `defaults`."""

    def __init__(self, args, entry, options, build):
        self.args, self.entry, self.options, self.build = args, entry, options, build
        self.ids = tuple(o["id"] for o in options)
        self.records, self.readings = {}, {}
        self.pool = concurrent.futures.ThreadPoolExecutor(max(1, args.jobs))
        self.nodes, self.node_lock, self.users = {}, threading.Lock(), {}
        self.cuts, self.notes = self.plan_cuts(), []

    def key(self, ids):
        chosen = [o for o in self.options if o["id"] in ids]
        text = json.dumps([self.entry, chosen, self.build], sort_keys=True, default=str)
        return hashlib.sha256(text.encode()).hexdigest()

    # -- shared stages -------------------------------------------------------

    def config_of(self, ids):
        config = load_yaml(self.entry["config"])
        for key, value in (self.entry.get("set") or {}).items():
            set_dotted(config, key, copy.deepcopy(value))
        return apply_options(config, [o for o in self.options if o["id"] in ids])

    def stage_keys(self, ids):
        return stage_keys(self.config_of(ids), self.entry["stages"])

    def chain(self, ids):
        """The chain keys of the arm with `ids` on, or None (not shared)."""
        if not self.cuts:
            return None
        try:
            keys = self.stage_keys(ids)
        except Exception as exc:  # noqa: BLE001 (the stage reports its own)
            status(self.args, f"{self.entry['name']}: not shared ({exc})")
            return None
        base = json.dumps([self.entry, self.build], sort_keys=True, default=str)
        return chain_keys(base, keys)

    def plan_cuts(self):
        """Where checkpoints go: before each stage (but the first) that is
        the first one an option of the list changes. Empty: nothing shared."""
        if getattr(self.args, "no_share", False) or not self.options:
            return []
        if getattr(self.args, "only_defaults", False) or "config" not in self.entry:
            return []
        stages = self.entry["stages"]
        try:
            base = self.stage_keys(())
            firsts = {
                o["id"]: first_difference(self.stage_keys((o["id"],)), base)
                for o in self.options
            }
        except Exception as exc:  # noqa: BLE001
            status(self.args, f"{self.entry['name']}: no stage is shared ({exc})")
            return []
        for option in self.options:
            first = firsts[option["id"]]
            found = "no stage" if first is None else stages[first]
            if found != option["stage"]:
                status(
                    self.args,
                    f"{self.entry['name']}: {option['id']} is listed at "
                    f"{option['stage']}; the first stage hash it changes is of {found}",
                )
        return sorted({f for f in firsts.values() if f})

    def launch(self, folder, label):
        """Run FOLDER/plan.json in its own process, under the heavy lock."""
        cmd = [sys.executable, str(Path(__file__).resolve()), "_arm", str(folder)]
        if platform.system() == "Linux":
            cmd = ["nice", "-n", "19", "ionice", "-c3", *cmd]
        if not self.args.no_lock:
            slots, mem = str(self.entry["slots"]), str(self.entry["mem"])
            cmd = [
                sys.executable,
                str(self.args.lock),
                "run",
                "--slots",
                slots,
                "--mem",
                mem,
                "--",
                *cmd,
            ]
        status(self.args, f"running {self.entry['name']}/{label}")
        with open(folder / "driver.log", "w", encoding="utf-8") as log:
            subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT)

    def node(self, key, stages, parent, ids):
        """The checkpoint with chain key `key`: (folder, record), made once
        however many arms ask (the others wait); None when the root has no
        room for one more copy of the MS."""
        with self.node_lock:
            future = self.nodes.get(key)
            mine = future is None
            if mine:
                future = self.nodes[key] = concurrent.futures.Future()
        if not mine:
            return future.result()
        try:
            result = self.make_node(key, stages, parent, ids)
        except BaseException as exc:
            future.set_exception(exc)
            raise
        future.set_result(result)
        return result

    def make_node(self, key, stages, parent, ids):
        name = f"{stages[-1]}-{key[:12]}"
        folder = Path(self.args.root) / self.entry["name"] / "shared" / name
        done = folder / "node.json"
        ms = state_paths(folder, Path(self.entry["ms"]).name)[0]
        if done.exists():
            record = json.loads(done.read_text(encoding="utf-8"))
            if record.get("key") == key and ("failed" in record or ms.exists()):
                return folder, record
        size = tree_bytes(self.entry["ms"])
        if free_bytes(self.args.root) < size * 1.3 * (max(1, self.args.jobs) + 1):
            status(self.args, f"{self.entry['name']}: no room for checkpoint {name}")
            return None
        folder.mkdir(parents=True, exist_ok=True)
        plan = {
            "key": key,
            "node": name,
            "entry": self.entry,
            "options": [o for o in self.options if o["id"] in ids],
            "from": str(parent) if parent else None,
            "stages": list(stages),
        }
        write_json(folder / "plan.json", plan)
        if done.exists():
            done.unlink()
        self.launch(folder, f"shared/{name}")
        if not done.exists():
            write_json(
                done,
                {
                    "key": key,
                    "node": name,
                    "stages": {},
                    "failed": "the checkpoint wrote no record",
                },
            )
        return folder, json.loads(done.read_text(encoding="utf-8"))

    def checkpoints(self, ids):
        """The checkpoints the arm with `ids` on starts from, made where
        they are not there yet: (folder of the last one or None, the records
        of the stages they hold, the index of the arm's first own stage, a
        failure or None)."""
        chain = self.chain(ids)
        parent, shared, at = None, {}, 0
        if chain is None:
            return parent, shared, at, None
        stages = self.entry["stages"]
        for cut in self.cuts:
            got = self.node(chain[cut - 1], stages[at:cut], parent, ids)
            if got is None:
                break
            parent, record = got
            with self.node_lock:
                self.users.setdefault(parent.name, set()).add(arm_name(ids, self.ids))
            for stage, result in record["stages"].items():
                shared.setdefault(stage, {**result, "shared": parent.name})
            if "failed" in record:
                return parent, shared, at, f"{record['failed']} (shared {parent.name})"
            at = cut
        return parent, shared, at, None

    def execute(self, ids):
        """The record of the arm with `ids` on (run now unless it exists)."""
        arm = arm_name(ids, self.ids)
        folder = Path(self.args.root) / self.entry["name"] / arm
        done = folder / "arm.json"
        key = self.key(ids)
        if done.exists():
            record = json.loads(done.read_text(encoding="utf-8"))
            if record.get("key") == key:
                return arm, record
            raise SystemExit(
                f"{done} is of another plan (list, entry or build changed): use a new --root"
            )
        folder.mkdir(parents=True, exist_ok=True)
        parent, shared, at, failed = self.checkpoints(ids)
        if failed:
            record = {
                "key": key,
                "arm": arm,
                "options": list(ids),
                "stages": shared,
                "failed": failed,
            }
            write_json(done, record)
            return arm, record
        plan = {
            "key": key,
            "arm": arm,
            "entry": self.entry,
            "options": [o for o in self.options if o["id"] in ids],
            "keep_ms": self.args.keep_ms,
            "hash_ms": getattr(self.args, "hash_ms", False),
            "from": str(parent) if parent else None,
            "stages": self.entry["stages"][at:],
            "shared": shared,
        }
        write_json(folder / "plan.json", plan)
        self.launch(folder, arm)
        if not done.exists():
            write_json(
                done,
                {
                    "key": key,
                    "arm": arm,
                    "options": list(ids),
                    "failed": "the arm wrote no record",
                },
            )
        return arm, json.loads(done.read_text(encoding="utf-8"))

    def sharing(self):
        """What the checkpoints held and saved, for the report; removes
        their MS, flag versions and run directory unless `--keep-ms`."""
        nodes, saved, copies = {}, 0.0, 0.0
        for future in self.nodes.values():
            got = future.result() if future.done() and not future.exception() else None
            if got is None:
                continue
            folder, record = got
            users = sorted(self.users.get(folder.name, ()))
            seconds = sum(s["seconds"] for s in record["stages"].values())
            nodes[folder.name] = {
                "stages": {k: v["seconds"] for k, v in record["stages"].items()},
                "copy_seconds": record.get("copy_seconds"),
                "arms": users,
            }
            saved += seconds * max(0, len(users) - 1)
            copies += record.get("copy_seconds") or 0.0
            if not self.args.keep_ms:
                for path in state_paths(folder, Path(self.entry["ms"]).name):
                    remove_tree(path)
        return {
            "cuts": [self.entry["stages"][c] for c in self.cuts],
            "checkpoints": nodes,
            "stage_seconds_not_rerun": saved,
            "checkpoint_copy_seconds": copies,
        }

    def read_many(self, groups):
        """The readings of several arms, run side by side."""
        groups = [tuple(g) for g in groups]
        todo = [g for g in dict.fromkeys(groups) if g not in self.records]
        for group, (arm, record) in zip(
            todo, self.pool.map(self.execute, todo), strict=True
        ):
            self.records[group] = (arm, record)
        if () not in self.records:
            raise SystemExit("the defaults arm must run first")
        base_arm, base = self.records[()]
        if "failed" in base:
            raise SystemExit(f"{self.entry['name']}: defaults failed: {base['failed']}")
        for group in groups:
            if group and group not in self.readings:
                arm, record = self.records[group]
                self.readings[group] = read_arm(
                    self.args.root, self.entry, arm, record, base_arm, base
                )
        return [self.readings.get(g, {"reading": "base"}) for g in groups]

    def worse_many(self, groups):
        return [r["reading"] == "worse" for r in self.read_many(groups)]

    def run(self):
        """Arms of batch-run.md section 2; returns the entry's report."""
        first = [()] if self.args.only_defaults or not self.ids else [(), self.ids]
        self.read_many(first)
        base_arm, base = self.records[()]
        report = {"culprits": [], "interactions": []}
        if len(first) == 2:
            # Take culprits out until what is left does not read worse; the
            # rest of one bisect can hold an interaction the halves hid.
            left, culprits = self.ids, []
            while left and self.readings[left]["reading"] == "worse":
                found = bisect(left, self.worse_many)
                culprits.extend(found)
                bad = {i for c in found for i in c}
                left = tuple(i for i in left if i not in bad)
                if left:
                    self.read_many([left])
            report["culprits"] = [list(c) for c in culprits]
            report["interactions"] = [list(c) for c in culprits if len(c) > 1]
            if culprits:
                report["rest"] = list(left)
            # Each option that is left gets its own arm, for its note's rule.
            if 1 < len(left) <= self.args.singletons:
                self.read_many([(i,) for i in left])
        report["arms"] = {}
        for group, (arm, record) in self.records.items():
            report["arms"][arm] = {
                "options": list(group),
                "seconds": record.get("seconds"),
                "copy_seconds": record.get("copy_seconds"),
                "stages": record.get("stages"),
                "flagged": record.get("flagged"),
                **self.readings.get(group, {"reading": "base"}),
            }
        report["sharing"] = self.sharing()
        report["hashes"] = {
            arm: {**record.get("hashes", {}), **record.get("ms_hashes", {})}
            for arm, record in self.records.values()
        }
        report["defaults"] = {"hashes": base.get("hashes", {})}
        if self.entry["score"] == "image-terms":
            terms = tool("image_terms")
            radii = tuple(self.entry.get("radii") or terms.RADII)
            numbers, _ = terms.measure(
                prefix_of(self.args.root, self.entry, base_arm), radii
            )
            report["defaults"]["numbers"] = numbers
        return report


def status(args, line):
    """Print a line and keep the last twelve in the status file."""
    with STATUS_LOCK:
        print(time.strftime("%H:%M:%S"), line, flush=True)
        if not args.status:
            return
        path = Path(args.status)
        old = path.read_text(encoding="utf-8").splitlines()[1:] if path.exists() else []
        head = f"# batch run {args.root} (updated {time.strftime('%Y-%m-%d %H:%M')})"
        lines = [head, *old[-12:], f"- {time.strftime('%H:%M')} {line}"]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def changed_files(new, old):
    """Names whose hash differs, or that only one side has."""
    return sorted(k for k in set(new) | set(old) if new.get(k) != old.get(k))


def read_drift(args, entry, report, previous):
    """`main`'s drift on an entry against an earlier batch.json."""
    old = (previous.get("entries") or {}).get(entry["name"])
    if not old:
        return {"reading": "no earlier run of this entry"}
    differing = changed_files(report["defaults"]["hashes"], old["defaults"]["hashes"])
    drift = {"since": previous.get("commit"), "files_differing": len(differing)}
    drift["files"] = differing[:20]
    if not differing:
        return {**drift, "reading": "no drift"}
    old_numbers = old["defaults"].get("numbers")
    if entry["score"] != "image-terms" or not old_numbers:
        return {**drift, "reading": "changed"}
    terms = tool("image_terms")
    radii = tuple(old_numbers["radii_arcmin"])
    spots = [tuple(p) for p in old_numbers["spots"]]
    mine, _ = terms.measure(prefix_of(args.root, entry, "defaults"), radii, spots=spots)
    compared = terms.compare(mine, old_numbers)
    return {**drift, "reading": compared["batch"], "ratios": compared["ratios"]}


def log_rows(batch):
    """Markdown rows for the log of research/batch-list.md. An option that
    is no culprit is read on its own arm, else on the arm of the options
    left on with it; never on `all` once `all` read worse."""
    rows = []
    for name, report in batch["entries"].items():
        arms = report["arms"]
        if "all" not in arms:
            continue
        culprits = {i for c in report["culprits"] for i in c}
        left = [o["id"] for o in batch["options"] if o["id"] not in culprits]
        together = next((a for a in arms.values() if a["options"] == left), None)
        for option in batch["options"]:
            ident = option["id"]
            own = next((a for a in arms.values() if a["options"] == [ident]), None)
            if ident in culprits:
                group = next(c for c in report["culprits"] if ident in c)
                others = ", ".join(i for i in group if i != ident)
                reading = "worse" + (f" (with {others})" if others else "")
                decision = "stays off; to its note"
            elif own:
                reading = f"{own['reading']} alone"
                decision = "its note's rule is read on its own arm"
            else:
                others = ", ".join(i for i in left if i != ident)
                reading = f"{together['reading']} with {others} on"
                decision = "needs its own arm for a claim"
            rows.append(
                f"| {batch['date']} `{batch['commit']}` {name} | `{ident}` | {reading} | {decision} |"
            )
    return rows


def table(name, report):
    """The lines of an entry's table: per arm its options, wall time, the
    stages it took from a checkpoint, the reading with its numbers, and the
    flagged fraction of its final MS (reported, not read; against
    `defaults` in percentage points)."""
    lines = []
    base = ((report["arms"].get("defaults") or {}).get("flagged") or {}).get("all")
    for arm, rec in report["arms"].items():
        numbers = rec.get("differences") or rec.get("ratios") or {}
        shown = ", ".join(
            f"{k} {v:+.4g}" if isinstance(v, float) else f"{k} {v}"
            for k, v in numbers.items()
        )
        took = f"{rec['seconds']:.0f} s" if rec.get("seconds") else "-"
        line = f"{name} {arm} [{', '.join(rec['options']) or '-'}] {took}: {rec['reading']} {shown}".rstrip()
        flagged = (rec.get("flagged") or {}).get("all")
        if flagged is not None:
            line += f"; flagged {100 * flagged:.3f} %"
            if arm != "defaults" and base is not None:
                line += f" ({100 * (flagged - base):+.3f} pt)"
        shared = [k for k, v in (rec.get("stages") or {}).items() if v.get("shared")]
        if shared:
            line += f"; shared {', '.join(shared)}"
        lines.append(line)
    sharing = report.get("sharing") or {}
    if sharing.get("checkpoints"):
        lines.append(
            f"{name} shared: {len(sharing['checkpoints'])} checkpoint(s) before "
            f"{', '.join(sharing['cuts'])}; {sharing['stage_seconds_not_rerun']:.0f} s "
            f"of stages not run again, {sharing['checkpoint_copy_seconds']:.0f} s "
            "of checkpoint copies"
        )
    return lines


def cmd_same(args):
    """Compare the hashes.json of two roots, arm by arm."""
    a, b = (json.loads(Path(x).read_text(encoding="utf-8")) for x in (args.a, args.b))
    differing = 0
    for entry in sorted(set(a) | set(b)):
        arms_a, arms_b = a.get(entry) or {}, b.get(entry) or {}
        for arm in sorted(set(arms_a) | set(arms_b)):
            if arm not in arms_a or arm not in arms_b:
                print(f"{entry} {arm}: in one root only")
                differing += 1
                continue
            files = changed_files(arms_a[arm], arms_b[arm])
            differing += len(files)
            total = len(set(arms_a[arm]) | set(arms_b[arm]))
            print(f"{entry} {arm}: {len(files)} of {total} files differ")
            for name in files[:20]:
                print(f"  {name}")
    print("same" if not differing else "different")
    return 0 if not differing else 1


def cmd_plan(args):
    options = load_options(args.list)
    entries = load_set(args.set, args.entry)
    clash = conflicts(options)
    for a, b, key in clash:
        print(f"conflict: {a} and {b} both change {key}")
    print(f"{len(options)} option(s): {', '.join(o['id'] for o in options) or 'none'}")
    for entry in entries:
        ms = Path(entry["ms"])
        size = tree_bytes(ms) if ms.exists() else None
        where = f"{size / 1e9:.1f} GB" if size is not None else "MISSING"
        arms = "defaults" + (", all" if options else "")
        print(
            f"{entry['name']}: {', '.join(entry['stages'])}; score {entry['score']}; "
            f"{entry['slots']} slots, {entry['mem']} GB; MS {where}; first arms: {arms}"
        )
    missing = [e["name"] for e in entries if not Path(e["ms"]).exists()]
    return 2 if clash or missing else 0


def cmd_run(args):
    options = [] if args.only_defaults else load_options(args.list)
    entries = load_set(args.set, args.entry)
    clash = conflicts(options)
    if clash:
        for a, b, key in clash:
            print(f"conflict: {a} and {b} both change {key}")
        return 2
    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)
    version, commit = build_of(sys.executable)
    build = {"version": version, "commit": commit}
    for entry in entries:
        need = tree_bytes(entry["ms"]) * max(1, args.jobs) * 1.3
        free = free_bytes(root)
        if need > free:
            raise SystemExit(
                f"{entry['name']}: {args.jobs} arm(s) need {need / 1e9:.0f} GB, "
                f"{free / 1e9:.0f} GB free under {root}"
            )
    batch = {
        "date": datetime.date.today().isoformat(),
        "host": platform.node(),
        "commit": commit,
        "version": version,
        "tool": describe(REPO),
        "options": options,
        "entries": {},
    }
    previous = (
        json.loads(Path(args.previous).read_text(encoding="utf-8"))
        if args.previous
        else None
    )
    hashes = {}
    for entry in entries:
        report = Run(args, entry, options, build).run()
        if previous:
            report["drift"] = read_drift(args, entry, report, previous)
        hashes[entry["name"]] = report.pop("hashes")
        batch["entries"][entry["name"]] = report
        write_json(root / "batch.json", batch)
        write_json(root / "hashes.json", hashes)
        for line in table(entry["name"], report):
            print(line)
        if report["culprits"]:
            print(
                f"{entry['name']} culprits: {report['culprits']}; rest: {report.get('rest', [])}"
            )
        if previous:
            print(f"{entry['name']} drift: {json.dumps(report['drift'])}")
    for row in log_rows(batch):
        print(row)
    status(args, f"done: {root / 'batch.json'}")
    return 0


def next_commit(commits, marks):
    """Bisect bookkeeping: `commits` old to new (the old run's commit left
    out, the new run's last); `marks` commit -> "same" (its defaults hashes
    equal the old run's) or "changed". Returns ("first", commit) when the
    first changed commit is known, else ("test", commit)."""
    low = -1
    high = len(commits) - 1
    for index, commit in enumerate(commits):
        mark = marks.get(commit)
        if mark == "same":
            low = max(low, index)
        elif mark == "changed":
            high = min(high, index)
    if low >= high:
        raise SystemExit(
            "marks are not monotone: a commit after a changed one is marked same"
        )
    if high - low == 1:
        return "first", commits[high]
    return "test", commits[(low + high) // 2]


def cmd_drift(args):
    old = json.loads(Path(args.old).read_text(encoding="utf-8"))
    new = json.loads(Path(args.new).read_text(encoding="utf-8"))
    a, b = (x["entries"][args.entry]["defaults"]["hashes"] for x in (old, new))
    differing = changed_files(b, a)
    print(
        f"{args.entry}: {len(differing)} of {len(set(a) | set(b))} files differ between {old['commit']} and {new['commit']}"
    )
    if not differing:
        return 0
    if old["commit"] == new["commit"]:
        print("both runs are of one commit: the difference is not a change of main")
        return 1
    clean = [str(c).replace("-dirty", "") for c in (old["commit"], new["commit"])]
    listed = subprocess.run(
        [
            "git",
            "-C",
            str(args.repo),
            "rev-list",
            "--first-parent",
            "--reverse",
            f"{clean[0]}..{clean[1]}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    commits = listed.stdout.split()
    if listed.returncode or not commits:
        raise SystemExit(
            f"no first-parent commits between the two runs in {args.repo}: {listed.stderr.strip()}"
        )
    marks = {}
    for mark in args.mark or []:
        commit, _, value = mark.partition("=")
        full = [c for c in commits if c.startswith(commit)]
        if len(full) != 1 or value not in ("same", "changed"):
            raise SystemExit(
                f"--mark {mark}: need COMMIT=same|changed, COMMIT one of the {len(commits)} between the runs"
            )
        marks[full[0]] = value
    what, commit = next_commit(commits, marks)
    if what == "first":
        print(f"first commit whose defaults differ: {commit}")
    else:
        print(
            f"{len(commits)} commits, {len(marks)} marked; next: build {commit}, run `batch_run.py run --only-defaults` there, and mark it"
        )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "run"):
        p = sub.add_parser(name)
        p.add_argument("--set", required=True, help="the set file (YAML)")
        p.add_argument("--list", default=LIST, help="the list of waiting options")
        p.add_argument("--entry", action="append", help="only this entry (repeatable)")
    p.add_argument(
        "--root", required=True, help="the run root (large; one per batch run)"
    )
    p.add_argument("--only-defaults", action="store_true", help="the defaults arm only")
    p.add_argument(
        "--jobs",
        type=int,
        default=2,
        help="arms side by side (each takes its own lock hold)",
    )
    p.add_argument(
        "--singletons", type=int, default=6, help="one arm per option up to this many"
    )
    p.add_argument("--previous", help="an earlier batch.json, to read main's drift")
    p.add_argument("--status", help="a status file to keep (outputs/status/<task>.md)")
    p.add_argument("--keep-ms", action="store_true", help="keep each arm's MS copy")
    p.add_argument(
        "--no-lock", action="store_true", help="do not take the heavy lock (tests)"
    )
    p.add_argument(
        "--no-share",
        action="store_true",
        help="every arm runs its whole chain (no shared stages)",
    )
    p.add_argument(
        "--hash-ms",
        action="store_true",
        help="hashes.json also holds each arm's final MS and flag versions",
    )
    lock = Path.home() / "Github" / "rang" / "tools" / "heavy_lock.py"
    p.add_argument(
        "--lock", default=lock if lock.exists() else REPO / "tools" / "heavy_lock.py"
    )
    p = sub.add_parser("drift")
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("--entry", required=True)
    p.add_argument("--repo", default=REPO)
    p.add_argument("--mark", action="append", metavar="COMMIT=same|changed")
    p = sub.add_parser("same")
    p.add_argument("a")
    p.add_argument("b")
    p = sub.add_parser("_arm")
    p.add_argument("folder")
    args = parser.parse_args(argv)
    if args.command == "_arm":
        return run_arm(args.folder)
    commands = {"plan": cmd_plan, "run": cmd_run, "drift": cmd_drift, "same": cmd_same}
    return commands[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
