#!/usr/bin/env bash
# Run a single local QA job and its descendants in a transient user cgroup.
# No system configuration changes, no uncapped fallback.
set -euo pipefail

check_host() {
  awk '/^MemAvailable:/ {ok = $2 >= 8 * 1024 * 1024} END {exit !ok}' /proc/meminfo &&
    awk '$1 == "some" {split($2,a,"="); split($3,b,"="); ok=(a[2]<1 && b[2]<2)} END {exit !ok}' /proc/pressure/memory &&
    awk '$1 == "full" {split($2,a,"="); split($3,b,"="); ok=(a[2]<5 && b[2]<5)} END {exit !ok}' /proc/pressure/io &&
    awk -v cpus="$(nproc)" '{exit !($1 < cpus * 0.75)}' /proc/loadavg
}

if [[ ${1:-} == --inside ]]; then
  shift
  group=/sys/fs/cgroup$(awk -F: '$1=="0" {print $3}' /proc/self/cgroup)
  [[ $(<"$group/cpu.max") == '50000 100000' &&
     $(<"$group/memory.max") == 1610612736 &&
     $(<"$group/memory.swap.max") == 0 &&
     $(<"$group/pids.max") == 192 ]] || { echo "QA limits unavailable" >&2; exit 78; }
  check_host || { echo "Host busy, QA skipped" >&2; exit 75; }
  ionice -c 3 -- "$@" &
  job=$!
  while kill -0 "$job" 2>/dev/null; do
    sleep 2
    if ! check_host; then
      echo "Host pressure, stopping QA cgroup" >&2
      exit 75
    fi
  done
  wait "$job"
  exit $?
fi

[[ $# -gt 0 ]] || { echo "Usage: $0 command [args...]" >&2; exit 64; }
check_host || { echo "Host busy, QA skipped" >&2; exit 75; }
exec systemd-run --user --pipe --wait --collect --same-dir --unit=gildra-rotation-local-qa \
  -p CPUQuota=50% -p MemoryHigh=1280M -p MemoryMax=1536M -p MemorySwapMax=0 \
  -p TasksMax=192 -p Nice=15 -p RuntimeMaxSec=15min -p TimeoutStopSec=5s \
  -p KillMode=control-group -p OOMPolicy=kill --setenv=PATH="$PATH" \
  --setenv=GOMAXPROCS=1 --setenv=GOFLAGS=-p=1 --setenv=RAYON_NUM_THREADS=1 \
  -- /bin/bash "$(realpath "$0")" --inside "$@"
