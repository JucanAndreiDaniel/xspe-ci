#!/bin/bash
# the machine's default kit, its CPU recompiled, in ./kit.out
set -eu; M=$1; export PATH=/usr/lib/llvm-23/bin:$PATH; s=$SECONDS; mkdir -p out; cd xspe
cmake -S . -B build -G Ninja -DXSPE_ENABLE_TESTING=OFF -DXSPE_MACHINE=$M -DXSPE_MACHINE_INTERP=OFF -DXSPE_ISEL_SUPEROPT=OFF -DXSPE_PLAN_SET=OFF \
 -DXSPE_KIT_CC=cc -DCMAKE_C_COMPILER=clang -DXSPE_KIT_PARTS=8 > ../out/cmake.log 2>&1 || { tail -40 ../out/cmake.log; exit 1; }
grep -i "recompil\|interpret\|host" ../out/cmake.log | head -12
t=$(ninja -C build -t targets all | grep -oE '^kit\.[^:/ ]*: C_EXEC' | head -1 | cut -d: -f1); echo "target $t"; [ -n "$t" ]
ninja -C build "$t" > ../out/ninja.log 2>&1 || { grep -aE '^ctil: |rror:|FAILED' ../out/ninja.log | head -20 | cut -c1-600; tail -15 ../out/ninja.log | cut -c1-600; exit 1; }
cp "build/$t" ../kit.out; echo "$t after $((SECONDS - s)) s"
