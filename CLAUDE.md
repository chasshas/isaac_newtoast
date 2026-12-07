# Instructions for Claude Code in this repository

This is the shared repository of **MACROHARD** (custom computers from discrete 74-series logic). Read `README.md`
and `claude/handover-2026-11-30.md` first. The repo holds the ISA **Isaac Newtoast**, its toolchain, the decision log
and the component registry. Hardware-first project; machines are shown at exhibitions and used for real work.

## Rules

- **Naming:** aliases and codes are assigned by the owner only. Never invent, rename, merge or reuse one. A missing
  code is normal, not an omission. Propose names as **PROPOSED**. Only "Isaac Newtoast" is an alias so far.
- **Machines and versions are separate configurations.** CPU, word size, clock, logic family and memory map can
  differ; do not carry assumptions across. Ask which machine or version if it matters.
- **Interfaces are contracts** (ports, memory map, bus, microcode, connector pinouts). Before changing one, list every
  affected component, tool, program and machine; update them in the same change.
- **Docs follow design:** update `claude/decision-log.md` (new DL entry), `claude/component-registry.md` and affected
  docs in the same commit. The decision log wins over other documents.
- **ISA changes (DL-010):** review, DL entry, new revision number, regenerate microcode (`python3 microcode.py`),
  update the emulator, disassembler, tests and docs, then run `tools/loop.sh`.
- **No datasheet figures from memory.** Use `tests/datasheets/` or the manufacturer's datasheet with the exact part
  number; say so when a figure is unverified. Never invent part numbers.
- For TTL design work check: logic family and level compatibility, fan-out, worst-case timing (setup/hold),
  bus contention, unused inputs, decoupling, current and power budget, signal integrity, part availability.
  Show the calculations.
- Do not state repo or hardware status you have not verified (tests run, order outcome, parts on hand).
- Everything in the repo is English. Commit messages: `<alias or area>: short summary`, one logical change each.

## Commands

```
pip install -r requirements.txt
python3 tests/test_cpu.py        # unit tests
python3 tests/doccheck.py        # doc numbers vs tools
tools/loop.sh                    # all stages (doom8v3 about 4 min on Linux, 8 on Windows, 12 on macOS); exit code = failing stages
```
