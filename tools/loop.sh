#!/usr/bin/env bash
# isaac_newtoast ISA improvement loop: one command runs every check and saves results.
# Exit code = number of failing stages. Results go to tests/results/<timestamp>/.
set -u
cd "$(dirname "$0")/.."
TS=$(date +%Y%m%d_%H%M%S)
OUT="tests/results/$TS"
mkdir -p "$OUT"
FAIL=0

run() {  # run NAME CMD...
  local name=$1; shift
  "$@" > "$OUT/$name.txt" 2>&1
  local rc=$?
  if [ $rc -eq 0 ]; then echo "PASS  $name"; else echo "FAIL  $name (see $OUT/$name.txt)"; FAIL=$((FAIL+1)); fi
}

run unit_tests      python3 tests/test_cpu.py
run rules_check     python3 tests/rules_check.py
run assemble_1isa   python3 isaac_newtoast.py asm tests/examples_1isa.asm
run run_sample      python3 isaac_newtoast.py run tests/sample_loop.asm
run timing_b2      python3 tests/timing_b2.py
run simulate       python3 tests/simulate.py
run game_sim       python3 tests/game_sim.py
run disasm         python3 tests/disasm_check.py
run doom8          python3 games/doom8/run_doom8.py
run doom8v3        python3 games/doom8v3/run_doom8v3.py
run microcode      python3 microcode.py
run ntf            python3 tests/ntf_check.py
run spec_probe     python3 tests/spec_probe.py
run bughunt_mc     python3 tools/bughunt_mc.py 1000 4243
run bughunt        python3 tools/bughunt.py 100 2027 300
run diag           python3 tests/diag/run_diag.py --quick
run hw_cpu         python3 hardware/check_cpu.py --quick
run hw_clock       python3 hardware/check_clock.py --quick
run hw_io          python3 hardware/check_io.py --quick
run hw_video       python3 hardware/check_video.py --quick
run hw_conn        python3 hardware/check_connectors.py
run hw_power       python3 hardware/check_power.py
run romprog        python3 tests/romprog/test_romprog.py
run system_rom     python3 tests/rom/test_system_rom.py
run rom_games      python3 tests/rom/test_games.py
run rom_pack       python3 tests/rom/test_pack.py

# counts come from the tool, not from docs
python3 - > "$OUT/counts.txt" 2>&1 <<'PY'
import isaac_newtoast as d
ops = set()
for i in d.INSTRS:
    mh = (i.mask >> 8) & 0xFF; mt = (i.match >> 8) & 0xFF
    ops |= {v for v in range(256) if v & mh == mt}
enc = sum(2 ** (16 - bin(i.mask).count("1")) for i in d.INSTRS)
print(f"instruction_lines={len(d.INSTRS)}")
print(f"mnemonics={len({i.name for i in d.INSTRS})}")
print(f"opcodes_used={len(ops)}/256")
print(f"encodings={enc}/65536")
PY
cat "$OUT/counts.txt"

# keep the result files in the repo copies used by the docs (LF endings, also when Python ran on Windows)
tr -d '\r' 2>/dev/null < "$OUT/run_sample.txt" > tests/sample_loop.result.txt
tr -d '\r' 2>/dev/null < "$OUT/rules_check.txt" > tests/rules_check.result.txt

rm -rf __pycache__ tests/__pycache__ compiler/__pycache__ hardware/__pycache__
echo "results: $OUT  failing_stages=$FAIL"
exit $FAIL
