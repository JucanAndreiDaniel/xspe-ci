#!/bin/bash
# off, fill, take, check: each in a new folder that gets only the shader cache of the run before. Ends well when the four reports are the same, blocks were
# taken and none differs.
set -u; M=$1 V=1.31.0; B=https://github.com/scarletnx/amberlith/releases/download/v$V; X=; mkdir -p out img; get() { curl -sSfL --retry 8 --retry-all-errors -o "img/$1" "$B/$1" || exit 1; }
case $M in
ps1) get amberlith-ps1-disc-$V.zip; (cd img; unzip -q *.zip); I=$(find img -name '*.cue' | head -1); X="--cards --frames 36000";;
ps2) get amberlith-ps2-$V.iso; I=img/amberlith-ps2-$V.iso; X="--cards --frames 360000";;
ctr) get amberlith-$V.3dsx; I=img/amberlith-$V.3dsx; X="--frames 1000000 --insns 20000000000";;
gba) get amberlith-$V.gba; I=img/amberlith-$V.gba; X="--frames 20000";;
nds) get amberlith-$V.nds; I=img/amberlith-$V.nds; X="--frames 20000";;
nx) get amberlith-$V.nro; I=img/amberlith-$V.nro; X="--frames 20000";;
# no Amberlith for these: the program that the tree's own test makes, or one of the public test suite
dreamcast) python3 xspe/tests/sys/dreamcast/mkdreamcast.py img/1st_read.bin img/test.elf; I=img/test.elf; X="--frames 600";;
ngage) python3 xspe/tests/sys/ngage/mkngage.py img/test.app img/test.elf; I=img/test.app; X="--frames 600";;
n64) P=/usr/lib/llvm-23/bin; [ -x $P/llvm-mc ] || P=/usr/bin
 $P/llvm-mc --triple=mips-unknown-unknown -mcpu=mips3 -filetype=obj -o img/i.o xspe/tests/sys/n64/gpustate.s && $P/llvm-objcopy -O binary --only-section=.text img/i.o img/image.z64 || exit 1
 I=img/image.z64; X="--frames 600";;
psp) curl -sSfL --retry 8 -o img/t.prx https://raw.githubusercontent.com/hrydgard/pspautotests/master/tests/cpu/cpu_alu/cpu_alu.prx || exit 1; I=img/t.prx; X="--frames 600";;
esac
[ -s "$I" ] || { echo "no program"; exit 1; }
readelf -h kit.out | grep "Type:"; cat /proc/sys/kernel/randomize_va_space  # the image moves between the runs: DYN and 2
C=; bad=0; first=
for r in "off 0" "fill 1" "take 1" "check 2"; do set -- $r; F=fs-$1; mkdir -p "$F"; [ -n "$C" ] && cp -r "$C" "$F/shader-cache"; s=$(date +%s.%N); L=out/$1.log
 timeout 1500 ./kit.out "$I" --headless --deterministic --input-dev none --no-gpu $X --fs-root "$F" --kept-translations $2 > "$L" 2>&1; e=$?
 [ -d "$F/shader-cache" ] && C=$F/shader-cache
 m=$(grep -a '"type"\|^tty: \|^run: blocks\|^run: instructions [0-9]' "$L" | md5sum | cut -c1-12); [ -z "$first" ] && first=$m; [ "$m" = "$first" ] || bad=1
 echo "$1: exit $e, $(echo "scale=1;($(date +%s.%N)-$s)/1" | bc) s, $(grep -ac '"type":"case"' "$L") cases, report $m"
 grep -a "^kept trans\|^run: blocks\|^run: instructions [0-9]" "$L" | cut -c1-320; [ $e = 0 ] || tail -5 "$L" | cut -c1-300; done
grep -aqE "^kept trans.* differ 0$" out/check.log && grep -aqE "disk, [1-9][0-9]* taken" out/take.log || bad=1
[ $bad = 0 ] && echo "verdict: the same" || { echo "verdict: LOOK"; exit 1; }
