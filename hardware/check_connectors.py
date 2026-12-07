#!/usr/bin/env python3
"""Check the inter-board connector pinout (hardware/connectors.py, DL-021) against the board netlists.

1. Pinout: pins numbered 1..N, no net twice on a connector, at most 8 signals between two GND pins, a GND pin on
   both sides of CLK and OSC, every driver a board of the connector.
2. Boards: the CPU board, the clock module, the I/O board and the video card are built into one netlist (as
   check_clock.py and check_io.py do in pairs), each chip tagged with its board. Every net with pins on two boards
   must be on a connector that joins those boards (a net name shared by accident would be a false connection); every
   connector net must exist on its driver board with an output there, no other board may drive it (DB0-7 excepted:
   three-state), and reserved pins have no net anywhere.
3. Closure: the static check of the four-board netlist finds nothing: every input on every board is driven from
   some board (VBLANK and VBUSY by the video card since DL-022).
4. Fault injection: a device moved to the wrong port strobe (SOUND on nPW12) must fail the load rule, which
   exempts only the explicit DL-021 spare strobes (`connectors.SPARE_STROBES`).

    python3 hardware/check_connectors.py
"""
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import clock  # noqa: E402
import cpu  # noqa: E402
import ioboard  # noqa: E402
import video  # noqa: E402
from connectors import CONNECTORS, NETLISTED, numbered, signal_pins  # noqa: E402
from parts import PARTS, is_output  # noqa: E402

THREE_STATE_BUS = {f"DB{i}" for i in range(8)}


def combined():
    """CPU board + clock module + I/O board + video card in one netlist; returns (design, problems, board of each
    chip)."""
    d = cpu.build()
    d.board = "clock"                 # gates are packed per board, as on the boards built from report.py
    clock.build(d)
    d.board = "io"
    ioboard.build(d)
    d.board = "video"
    video.build(d)
    d.materialize_passives(sips=set(cpu.MODULES))     # as check_io.py: the CPU board takes the 10k SIPs
    of_module = {m: b for b, mods in (("cpu", cpu.MODULES), ("clock", clock.MODULES), ("io", ioboard.MODULES),
                                      ("video", video.MODULES)) for m in mods}
    board = {id(c): of_module[c.module] for c in d.chips}
    problems = d.finalize(cpu.MODULES + clock.MODULES + ioboard.MODULES + video.MODULES)
    return d, problems, board


def pinout_checks():
    out = []
    for conn in CONNECTORS:
        pins = numbered(conn)
        name = conn["title"]
        nets = [net for _, net, _, _ in pins if net not in (None, "GND")]
        out.append((f"{name}: {len(pins)} pins, {len(nets)} signals, no net twice", len(nets) == len(set(nets)), ""))
        run, worst = 0, 0
        for _, net, _, _ in pins:
            run = 0 if net == "GND" else run + 1
            worst = max(worst, run)
        out.append((f"{name}: at most 8 signals between GND pins", worst <= 8, f"longest run {worst}"))
        ok = pins[0][1] == "GND" and pins[-1][1] == "GND"
        out.append((f"{name}: GND at both ends", ok, ""))
        for i, (n, net, _, _) in enumerate(pins):
            if net in ("CLK", "OSC"):
                ok = 0 < i < len(pins) - 1 and pins[i - 1][1] == "GND" and pins[i + 1][1] == "GND"
                out.append((f"{name}: pin {n} {net} has GND on both sides", ok, ""))
        bad = [f"{n} {net}" for n, net, drv, _ in signal_pins(conn) if drv not in conn["boards"]]
        out.append((f"{name}: every driver is a board of the connector", not bad, ", ".join(bad)))
        bad = [n for n, net, drv, _ in pins if (net is None) != (drv == "reserved")]
        out.append((f"{name}: reserved pins have no net", not bad, str(bad)))
    return out


def board_checks(d, board):
    out = []
    boards_of = defaultdict(set)          # net -> boards with a pin on it
    drivers_on = defaultdict(set)         # net -> boards with an output on it
    for net, pins in d.nets.items():
        if net in ("VCC", "GND"):
            continue
        for c, p in pins:
            boards_of[net].add(board[id(c)])
            if not PARTS[c.ptype].get("passive") and is_output(c.ptype, p):
                drivers_on[net].add(board[id(c)])
    carried = defaultdict(set)            # net -> boards joined by a connector carrying it
    for conn in CONNECTORS:
        for _, net, _, _ in signal_pins(conn):
            carried[net] |= set(conn["boards"])
    shared = sorted(n for n, b in boards_of.items() if len(b) > 1)
    bad = [f"{n} on {sorted(boards_of[n])}" for n in shared if not boards_of[n] <= carried.get(n, set())]
    out.append((f"{len(shared)} nets are on two or more boards; each on a connector joining those boards",
                not bad, "; ".join(bad)))
    for conn in CONNECTORS:
        name = conn["title"]
        for n, net, drv, _ in signal_pins(conn):
            if drv in NETLISTED:
                drv_on = drivers_on.get(net, set())
                if drv_on:
                    ok = drv in drv_on and (net in THREE_STATE_BUS or drv_on == {drv})
                    what = f"driven by the {drv} board only" + (" (three-state bus)" if net in THREE_STATE_BUS else "")
                else:                      # a source that is not in the netlist (OSC: the oscillator can)
                    ok = net in d.externals and drv in boards_of.get(net, set())
                    what = f"off-netlist source on the {drv} board ({d.externals.get(net, '')[:40]}...)"
                out.append((f"{name} pin {n} {net}: {what}", ok, f"drivers on {sorted(drv_on)}"))
            else:                          # a board not netlisted, or reserved: no netlisted board may drive it
                ok = not drivers_on.get(net, set())
                out.append((f"{name} pin {n} {net}: from the {drv} (not netlisted), no netlisted board drives it",
                            ok, ""))
            loads = sorted(b for b in boards_of.get(net, set()) if b in conn["boards"] and b != drv)
            spare = conn.get("spare", lambda _: False)(net)
            if drv in NETLISTED and not loads and not any(b not in NETLISTED for b in conn["boards"]):
                out.append((f"{name} pin {n} {net}: " + ("no load: spare port pin (DL-021 list), kept for a later "
                                                         "port device" if spare else "has a load on the far board"),
                            spare, ""))
            elif spare and loads:
                out.append((f"{name} pin {n} {net}: listed as spare (DL-021) but has a load on {loads}: update the "
                            "spare list", False, ""))
    return out


def rewire(d, old, new, boards, board):
    """Fault injection: move every pin of net `old` on the given boards to net `new` (a miswired strobe)."""
    keep = []
    for c, p in d.nets[old]:
        if board[id(c)] in boards:
            c.conn[p] = new
            d.nets[new].append((c, p))
        else:
            keep.append((c, p))
    d.nets[old] = keep


def faults():
    """Each injected wiring fault must make a board check fail (the row named)."""
    out = []
    d, _, board = combined()
    rewire(d, "nPW11", "nPW12", {"io"}, board)       # SOUND clocked from the TONE strobe instead of its own
    bad = [name for name, ok, _ in board_checks(d, board) if not ok]
    out.append(("fault: SOUND (74HC74) clocked from nPW12 instead of nPW11 -> caught (nPW11 has no load and is not "
                "a DL-021 spare)", any("nPW11" in b for b in bad), "; ".join(bad[:2])))
    return out


def closure(problems):
    return [("four-board netlist: static check clean (every input driven from some board)", not problems,
             "; ".join(problems[:5]))]


def main():
    fails = 0
    d, problems, board = combined()
    for title, rows in (("pinout", pinout_checks()), ("boards", board_checks(d, board)),
                        ("closure", closure(problems)), ("fault injection", faults())):
        print(f"== {title}")
        for name, ok, info in rows:
            print(("ok    " if ok else "FAIL  ") + name + (f"  [{info}]" if info and not ok else ""))
            fails += not ok
    print("PROBLEMS:", fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
