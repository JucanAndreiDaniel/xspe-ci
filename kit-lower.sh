#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# kit-lower.sh MACHINE MODE: does the kit of MACHINE in MODE still lower? In the xspe tree of this folder, with the ctil in ctil-bin/: the
# kit's Lisp to its C (kit.c), which is not compiled. The kit's plans come from the published set where one fits (XSPE_PLAN_SET=auto).
# What it keeps between runs is in ~/kit: search (the plan searches and the kept macro expansions). ctil's run cache is off, the kit's Lisp
# is new in each run that asks. The processor is x86-64-v3 whatever the runner has, so that its entries fit the next one.
# The summary gets the seconds of the configure and of the lowering, the most memory ctil took and the cache's size.
set -o pipefail
machine=$1 mode=$2
case "$machine$mode" in ''|*[!a-z0-9_]*) echo "'$machine' or '$mode' is no name"; exit 2;; esac
[ -x ctil-bin/ctil ] || { echo "no ctil-bin/ctil here"; exit 2; }
pkgs=()
for p in clang-18 llvm-18 lld-18 ninja-build libvulkan-dev time; do
  dpkg -s "$p" > /dev/null 2>&1 || pkgs+=("$p")
done
if [ ${#pkgs[@]} -gt 0 ]; then
  sudo apt-get update -qq && sudo apt-get install -y -qq --no-install-recommends "${pkgs[@]}" > apt.log 2>&1 || { tail -5 apt.log; exit 1; }
fi
K=$HOME/kit; mkdir -p "$K/search"; t=$SECONDS
configure() {
  cmake -S . -B kit-build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang-18 -DXSPE_MACHINE="$machine" -DXSPE_MODE="$mode" \
    -DXSPE_CPU_MODEL=x86-64-v3 "-DXSPE_NATIVE_CFLAGS=-march=x86-64-v3;-mtune=generic" -DXSPE_VK_LIMITS=spec -DXSPE_WITH_SDL3=OFF \
    -DXSPE_CTIL_GPU_BACKENDS=none -DXSPE_CTIL_WORKERS="$(nproc)" -DXSPE_KIT_PARTS=1 -DXSPE_KIT_LTO=OFF -DXSPE_CTIL_CACHE=OFF \
    -DXSPE_SEARCH_CACHE="$K/search" -DXSPE_SEARCH_CACHE_MAX=600 > configure.log 2>&1 || { tail -60 configure.log; exit 1; }
  grep -iE 'plan set|the plan searches' configure.log
  # the ctil that the job `ctil` made is taken as it is: its own rule leaves the build
  python3 "$(dirname "$0")/ctil-given.py" kit-build/build.ninja || exit 1
  mkdir -p kit-build/tools/ctil && cp ctil-bin/ctil kit-build/tools/ctil/ctil || exit 1
}
lower() { /usr/bin/time -f 'most memory: %M KB' -o kit-mem.txt ninja -C kit-build kit.c > kit-lower.log 2>&1; }
configure
# A tree that changes what a plan costs searches them all (half an hour), since a set may hide a cheaper one. Here only whether the kit lowers
# counts: the set is taken all the same, as in a tree that knows no main to differ from. What fails so is lowered again with every plan searched
main=$(git rev-parse -q --verify refs/remotes/origin/main) set=
if [ -n "$GITHUB_ACTIONS" ] && [ -n "$main" ] && grep -q 'Plan set: none.*this tree changes it' configure.log; then
  git update-ref -d refs/remotes/origin/main; set=", the plan set taken although the tree changes what plans cost"; configure
fi
c=$((SECONDS - t)); t=$SECONDS
lower; r=$?
if [ $r != 0 ] && [ -n "$set" ]; then
  echo "it does not lower with the plan set: once more, every plan searched"
  git update-ref refs/remotes/origin/main "$main"; set=", every plan searched: it did not lower with the plan set"; configure; lower; r=$?
fi
l=$((SECONDS - t)); mem=$(sed -n 's/^most memory: \([0-9]*\) KB$/\1/p' kit-mem.txt)
say="$machine $mode: $([ $r = 0 ] && echo "lowers, $(wc -c < kit-build/kit.c) bytes of C" || echo "**does not lower**"); configure $c s, lowering $l s, ctil's most memory $((${mem:-0} / 1024)) MiB, cache $(du -sm "$K" | cut -f1) MiB$set"
echo "$say"; echo "$say" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
if [ $r != 0 ]; then
  tail -60 kit-lower.log | cut -c1-600
  { echo '```'; grep -E '^(ctil:|FAILED)' kit-lower.log | tail -8 | cut -c1-600; echo '```'; } >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
fi
exit $r
