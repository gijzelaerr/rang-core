#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Cron entry point on nash. See docs/agents/dev-fixtures.md.
set -euo pipefail
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
export repo="$HOME/Github/rang"
export root="$HOME/Build/bench-nightly"
export tree="$root/main"
mkdir -p "$root/runs"
exec 9>>"$root/nightly.lock"
if ! flock -n 9; then
    echo "bench-nightly: another run still holds $root/nightly.lock" >&2
    exit 2
fi

run=$(mktemp -d "$root/runs/$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX")
weekday=$(date +%u)  # local day at launch, before either lock wait
export run weekday
exec 3>&2 >>"$run/nightly.log" 2>&1
finish() {
    local status=$?
    echo "$(date -Is) finished with status $status"
    if (( status != 0 )); then
        echo "bench-nightly: status $status, see $run/nightly.log" >&3
        if [[ -s "$run/report.md" ]]; then
            cat "$run/report.md" >&3
        fi
    fi
}
trap finish EXIT

build_main() {
    # A private ref avoids races with other fetches in the common repository.
    export GIT_TERMINAL_PROMPT=0
    git -C "$repo" fetch --no-tags --no-write-fetch-head --refmap= origin \
        refs/heads/main:refs/bench-nightly/main
    local commit
    commit=$(git -C "$repo" rev-parse --verify 'refs/bench-nightly/main^{commit}')
    echo "$(date -Is) fetched main $commit"
    if [[ ! -e "$tree" ]]; then
        git -C "$repo" worktree add --detach "$tree" "$commit"
    fi
    cd "$tree"
    if [[ -L "$tree" || ! -f .git ]] ||
        [[ $(git rev-parse --path-format=absolute --git-common-dir) != "$(realpath "$repo/.git")" ]] ||
        git symbolic-ref -q HEAD || ! git diff --quiet HEAD --; then
        echo "Refusing to update $tree: expected a clean detached worktree of $repo" >&2
        exit 2
    fi
    git switch --detach "$commit"

    export VIRTUAL_ENV="$tree/.venv" CARGO_BUILD_JOBS=4 RUSTUP_TOOLCHAIN=1.100.1
    export UV_DEFAULT_INDEX=https://pypi.org/simple UV_NO_CONFIG=1
    unset UV_INDEX UV_INDEX_URL UV_EXTRA_INDEX_URL PYTHONPATH
    if [[ ! -x .venv/bin/python ]]; then
        uv venv .venv
    fi
    uv pip install --python .venv/bin/python -r pyproject.toml maturin==1.16.0
    .venv/bin/python -m maturin develop --release --locked --uv
    echo "$commit" > "$run/commit"
}

measure_main() {
    cd "$tree"
    export PATH="$tree/.venv/bin:$PATH" LC_ALL=C
    unset PYTHONPATH
    # The exclusive hold may have queued for hours since the build.
    if [[ $(git rev-parse HEAD) != "$(<"$run/commit")" ]] || ! git diff --quiet HEAD --; then
        echo "Worktree changed while waiting for the timing hold" >&2
        exit 2
    fi
    local fixtures=(dev-smoke) fixture status=0
    if [[ $weekday == 7 ]]; then
        fixtures+=(dev-cal dev-img-3k)
    fi
    for fixture in "${fixtures[@]}"; do
        echo "$(date -Is) starting $fixture at $(git rev-parse HEAD)"
        local out="$run/$fixture" rc=0
        .venv/bin/python tools/dev_bench.py "$fixture" --threads 8 \
            --snel-cli "$tree/.venv/bin/snel" --out "$out" || rc=$?
        echo "$(date -Is) $fixture exited $rc"
        if [[ -f "$out/bench.json" ]]; then
            .venv/bin/python tools/bench_history.py record "$out/bench.json" || rc=2
        else
            echo "Missing $out/bench.json" >&2
            rc=2
        fi
        if (( rc == 0 )); then
            # Keep the receipt and logs. Only discard this run's stage products.
            rm -rf -- "$out/run"
        else
            status=2
        fi
    done
    .venv/bin/python tools/bench_history.py report >"$run/report.md" || {
        rc=$?
        if (( status == 0 )); then status=$rc; fi
    }
    echo "$(date -Is) report $run/report.md"
    exit "$status"
}

export -f build_main measure_main
echo "$(date -Is) waiting for shared build slots, run $run"
timeout --kill-after=1m 2h python3 "$repo/tools/heavy_lock.py" run --slots 4 --mem 8 -- \
    nice -n 19 ionice -c3 bash -euo pipefail -c build_main
echo "$(date -Is) waiting for exclusive timing hold"
timeout --kill-after=1m 4h python3 "$repo/tools/heavy_lock.py" run -- \
    nice -n 19 ionice -c3 bash -euo pipefail -c measure_main
