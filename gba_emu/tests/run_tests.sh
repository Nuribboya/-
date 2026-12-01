#!/usr/bin/env bash
# 공개 테스트 롬(jsmolka/gba-tests)을 받아서 에뮬레이터 정확도를 검사한다.
# 각 롬은 결과 레지스터(ARM/메모리/세이브/BIOS/NES 는 r12, Thumb 은 r7)가 0 이면 통과.
set -u
cd "$(dirname "$0")/.."
ROMS=tests/roms
BASE=https://raw.githubusercontent.com/jsmolka/gba-tests/master
mkdir -p "$ROMS"

# 이름:경로:결과레지스터
TESTS="arm:arm/arm.gba:r12 thumb:thumb/thumb.gba:r7 memory:memory/memory.gba:r12
bios:bios/bios.gba:r12 nes:nes/nes.gba:r12 sram:save/sram.gba:r12 none:save/none.gba:r12
flash64:save/flash64.gba:r12 flash128:save/flash128.gba:r12"

pass=0; fail=0
for t in $TESTS; do
  IFS=: read -r name path reg <<< "$t"
  rom="$ROMS/$name.gba"
  if [ ! -f "$rom" ]; then
    curl -sSfL -o "$rom" "$BASE/$path" || { echo "다운로드 실패: $path"; fail=$((fail+1)); continue; }
  fi
  out=$(./gbaemu "$rom" --frames 120 --regs --screenshot "$ROMS/$name.png" 2>&1)
  val=$(echo "$out" | grep -oE "\b$reg=[0-9A-F]+" | head -1 | cut -d= -f2)
  if [ "$val" = "00000000" ]; then
    echo "통과  $name"; pass=$((pass+1))
  else
    echo "실패  $name (첫 실패 테스트 번호 = $((16#${val:-0})))"; fail=$((fail+1))
  fi
done
echo "결과: 통과 $pass / 실패 $fail  (화면은 $ROMS/*.png)"
[ "$fail" -eq 0 ]
