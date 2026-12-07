"""Netlist builder: chips, nets, automatic packing of gates and mux halves into packages.

A design is written at the function level (`d.nand("x", "y")`, `d.chip("74HC574", ...)`); gates, flip-flop
halves, 139 halves, 153 halves and 157 channels are packed into packages per module (a 153 half or 157 channel
only joins a package whose shared select / enable pins carry the same nets). `finalize()` ties every unused
input to GND (or the inactive level), numbers the chips and runs the static checks; a control pin (/OE, /CE, /WE,
DIR, /CLR, /PRE, /LOAD, G, clock and enable pins) of a used unit that needed the default tie is reported as a
problem ("default tie"), so it must be connected explicitly.
"""
from collections import defaultdict

from parts import PARTS, pin_names, unit_roles, is_output, is_3state, NO_CONNECT

POWER = ("VCC", "GND")
# Pin roles that select, enable, clear, load or clock: finalize() still ties them when left unconnected (GND, or
# the inactive level from its table), but reports it as a problem, because a forgotten control pin tied by
# default silently changes behaviour. Unused units of a package (an empty 74HC74 half, 139 half) are exempt.
CONTROL_PINS = {"OE", "CE", "WE", "DIR", "CLR", "PRE", "LOAD", "G", "G1", "G2A", "G2B", "S", "SHLD", "CLKINH",
                "ENP", "ENT", "UP", "DOWN", "CLK"}


class Chip:
    def __init__(self, ptype, label, module):
        self.ptype, self.label, self.module = ptype, label, module
        self.conn = {}          # pin name -> net name
        self.units = []         # unit index -> label or None
        self.ref = None
        self.rom = None         # ROM image name for memories
        self.board = None       # board key when several boards are built into one design (Design.board)

    def pin_net(self):
        """{pin number: net} for every connected pin."""
        names = {v: k for k, v in pin_names(self.ptype).items()}
        return {names[n]: net for n, net in self.conn.items()}


class Design:
    def __init__(self, name):
        self.name = name
        self.chips = []
        self.nets = defaultdict(list)     # net -> [(chip, pin name)]
        self.pulls = {}                   # net -> "up" / "down"
        self.pull_ohms = {}               # net -> resistor value when not the default 10k
        self.notes = defaultdict(list)    # net -> notes
        self.externals = {}               # net -> description (driven from outside the board)
        self.keepers = {}                 # net -> note: holds its last value while no driver is enabled (DL-022)
        self.default_ties = []            # control pins finalize() had to tie by default (reported as problems)
        self._n = 0
        self.module = "misc"
        self.board = None                 # set when several boards share one design: packing stays per board

    # ---------------------------------------------------------------- basics
    def fresh(self, stem):
        self._n += 1
        return f"{stem}_{self._n}"

    def connect(self, chip, pin, net):
        if pin in chip.conn:
            raise ValueError(f"{chip.label}.{pin} connected twice ({chip.conn[pin]}, {net})")
        chip.conn[pin] = net
        self.nets[net].append((chip, pin))

    def chip(self, ptype, label, module=None, **conns):
        c = Chip(ptype, label, module or self.module)
        c.board = self.board
        self.chips.append(c)
        for pin, net in conns.items():
            self.connect(c, pin, net)
        return c

    def bus(self, chip, prefix, nets):
        for i, n in enumerate(nets):
            self.connect(chip, f"{prefix}{i}", n)

    def pull(self, net, direction, note="", ohms=10_000):
        self.pulls[net] = direction
        if ohms != 10_000:
            self.pull_ohms[net] = ohms
        if note:
            self.notes[net].append(note)

    def external(self, net, desc):
        self.externals[net] = desc

    # ---------------------------------------------------------------- unit allocation
    def _unit(self, ptype, label, shared=None, module=None):
        """Free unit of a package: same module first, then a package in the previous or next module of
        `self.order` (neighbouring breadboards), then any partly used package of the board (stock is short:
        fewest packages wins over short wires), else a new package. Only packages of the same board
        (`self.board`) are shared when several boards are built into one design."""
        module = module or self.module
        nunits = len(PARTS[ptype]["units"])
        order = getattr(self, "order", [])
        near = {module}
        if module in order:
            i = order.index(module)
            near |= set(order[max(0, i - 1):i + 2])
        for pass_ in (lambda c: c.module == module, lambda c: c.module in near, lambda c: True):
            for c in self.chips:
                if c.ptype != ptype or c.board != self.board or not pass_(c) or None not in c.units:
                    continue
                if shared is not None and getattr(c, "shared_nets", None) != shared:
                    continue
                k = c.units.index(None)
                c.units[k] = label
                return c, k
        c = Chip(ptype, f"{ptype} ({module})", module)
        c.board = self.board
        c.units = [None] * nunits
        self.chips.append(c)
        if shared is not None:
            c.shared_nets = shared
            names = {"74HC153": ("A", "B"), "74HC157": ("S", "G")}[ptype]
            for nm, net in zip(names, shared):
                self.connect(c, nm, net)
        c.units[0] = label
        return c, 0

    def _gate(self, fn, ptype, ins, out, label):
        out = out or self.fresh(fn)
        c, k = self._unit(ptype, label or out)
        roles = unit_roles(ptype)
        for r, net in zip(roles[:-1], ins):
            self.connect(c, f"u{k}.{r}", net)
        self.connect(c, f"u{k}.{roles[-1]}", out)
        return out

    def nand(self, a, b, out=None, label=None): return self._gate("nand", "74HC00", (a, b), out, label)
    def nor(self, a, b, out=None, label=None): return self._gate("nor", "74HC02", (a, b), out, label)
    def and_(self, a, b, out=None, label=None): return self._gate("and", "74HC08", (a, b), out, label)
    def or_(self, a, b, out=None, label=None): return self._gate("or", "74HC32", (a, b), out, label)
    def xor(self, a, b, out=None, label=None): return self._gate("xor", "74HC86", (a, b), out, label)
    def inv(self, a, out=None, label=None): return self._gate("inv", "74HC04", (a,), out, label)
    def nand3(self, a, b, c, out=None, label=None): return self._gate("nand3", "74HC10", (a, b, c), out, label)
    def and4(self, a, b, c, e, out=None, label=None): return self._gate("and4", "74HC21", (a, b, c, e), out, label)
    def and3(self, a, b, c, out=None, label=None): return self._gate("and3", "74HC11", (a, b, c), out, label)
    def sinv(self, a, out=None, label=None): return self._gate("inv", "74HC14", (a,), out, label)

    def buf125(self, oe, a, y, label=None):
        """One 74HC125 gate: y = a while /oe = 0, high impedance while /oe = 1."""
        c, k = self._unit("74HC125", label or y)
        for r, net in (("OE", oe), ("A", a), ("Y", y)):
            self.connect(c, f"u{k}.{r}", net)
        return y

    def ff(self, d, clk, q=None, nq=None, clr="VCC", pre="VCC", label=None):
        c, k = self._unit("74HC74", label or q or nq)
        if q is None and nq is None:
            q = self.fresh("q")
        for r, net in (("CLR", clr), ("D", d), ("CLK", clk), ("PRE", pre), ("Q", q)):
            if net is not None:
                self.connect(c, f"u{k}.{r}", net)
        if nq:
            self.connect(c, f"u{k}.nQ", nq)
        return q

    def dec139(self, g, a, b, outs, label):
        c, k = self._unit("74HC139", label)
        for r, net in (("G", g), ("A", a), ("B", b)):
            self.connect(c, f"u{k}.{r}", net)
        for i, net in enumerate(outs):
            if net:
                self.connect(c, f"u{k}.Y{i}", net)

    def mux153(self, sel, g, inputs, y, label=None):
        """sel = (A, B) select nets (A = LSB); inputs = (C0, C1, C2, C3)."""
        c, k = self._unit("74HC153", label or y, shared=tuple(sel))
        self.connect(c, f"u{k}.G", g)
        for i, net in enumerate(inputs):
            self.connect(c, f"u{k}.C{i}", net)
        self.connect(c, f"u{k}.Y", y)
        return y

    def mux157(self, sel, a, b, y, g="GND", label=None):
        """y = a when sel = 0, b when sel = 1."""
        c, k = self._unit("74HC157", label or y, shared=(sel, g))
        self.connect(c, f"u{k}.A", a)
        self.connect(c, f"u{k}.B", b)
        self.connect(c, f"u{k}.Y", y)
        return y

    # ---------------------------------------------------------------- passives
    def materialize_passives(self, sips=True):
        """LED groups (anode on the signal, cathode to a bussed 1k SIP to GND, DL-004) and pull resistors
        (bussed 10k SIPs for runs of 8 nets with the same direction in one module, single 10k otherwise; a pull
        with another value, e.g. 1k on a panel switch line, is always a single resistor).
        sips: True = SIPs allowed in every module; False = single resistors only (a board built after the CPU
        board, which takes every 10k SIP of the order); a set of module names = SIPs only in those modules."""
        colour = {"R": "LED3_R", "G": "LED3_G", "Y": "LED3_Y"}
        for label, nets, col in getattr(self, "led_groups", []):
            module = self.nets[nets[0]][0][0].module if self.nets[nets[0]] else self.module
            for k in range(0, len(nets), 8):
                part = nets[k:k + 8]
                sip = self.chip("SIP9_1K", f"LED resistors: {label}", module=module)
                self.connect(sip, "1", "GND")
                for j, net in enumerate(part):
                    led = self.chip(colour[col], f"LED {label} bit {k + j}", module=module)
                    cath = f"LEDK_{label}_{k + j}".replace(" ", "_")
                    self.connect(led, "1", net)
                    self.connect(led, "2", cath)
                    self.connect(sip, str(2 + j), cath)
        groups = defaultdict(list)
        single = {1_000: "R1K", 10_000: "R10K"}
        for net, direction in self.pulls.items():
            if net in self.pull_ohms:
                r = self.chip(single[self.pull_ohms[net]], f"pull-{direction} {net}",
                              module=self._pull_module(net))
                self.connect(r, "1", net)
                self.connect(r, "2", "VCC" if direction == "up" else "GND")
                continue
            groups[(self._pull_module(net), direction)].append(net)
        for (module, direction), nets in sorted(groups.items()):
            rail = "VCC" if direction == "up" else "GND"
            use_sip = sips if isinstance(sips, bool) else module in sips
            while use_sip and len(nets) >= 6:
                part, nets = nets[:8], nets[8:]
                sip = self.chip("SIP9_10K", f"pull-{direction} {', '.join(part[:2])}...", module=module)
                self.connect(sip, "1", rail)
                for j, net in enumerate(part):
                    self.connect(sip, str(2 + j), net)
            for net in nets:
                r = self.chip("R10K", f"pull-{direction} {net}", module=module)
                self.connect(r, "1", net)
                self.connect(r, "2", rail)

    def _pull_module(self, net):
        drv = [c for c, p in self.nets[net] if not PARTS[c.ptype].get("passive")]
        return drv[0].module if drv else self.module

    # ---------------------------------------------------------------- finalize
    def finalize(self, order=None):
        """Tie unused inputs, connect power, number the chips (module order), run the static checks."""
        tie = {"74HC139": {"G": "VCC"}, "74HC153": {"G": "VCC"}, "74HC74": {"CLR": "VCC", "PRE": "VCC"},
               "74HC125": {"OE": "VCC"}}
        for c in self.chips:
            p = PARTS[c.ptype]
            if p.get("passive"):
                continue
            names = pin_names(c.ptype)
            for num, nm in sorted(names.items()):
                if nm in c.conn or nm in NO_CONNECT.get(c.ptype, ()):
                    continue
                if nm in POWER:
                    self.connect(c, nm, nm)
                    continue
                if is_output(c.ptype, nm):
                    continue            # unused output: no connection
                role = nm.split(".", 1)[1] if "." in nm else nm
                net = tie.get(c.ptype, {}).get(role, "GND")
                self.connect(c, nm, net)
                c.tied = getattr(c, "tied", []) + [nm]
                unused_unit = "." in nm and c.units and c.units[int(nm[1:nm.index(".")])] is None
                if role in CONTROL_PINS and not unused_unit:
                    self.default_ties.append(f"{c.label}.{nm} ({c.ptype}): control pin left unconnected, "
                                             f"tied to {net} by default; connect it explicitly")
        mods = order or sorted({c.module for c in self.chips})
        key = {m: i for i, m in enumerate(mods)}
        self.chips.sort(key=lambda c: (key.get(c.module, 99), PARTS[c.ptype].get("passive", False), c.ptype))
        n = {"U": 0, "RN": 0, "R": 0, "D": 0, "SW": 0, "J": 0}
        for c in self.chips:
            pre = ("RN" if c.ptype.startswith("SIP") else "R" if c.ptype.startswith("R")
                   else "D" if c.ptype.startswith("LED") else "SW" if c.ptype == "TOGGLE"
                   else "J" if c.ptype == "HDR" else "U")
            n[pre] += 1
            c.ref = f"{pre}{n[pre]}"
        return [f"default tie: {w}" for w in self.default_ties] + self.check()

    def check(self):
        problems = []
        for net, pins in self.nets.items():
            if net in POWER or all(PARTS[c.ptype].get("passive") for c, _ in pins):
                continue
            drivers = [(c, p) for c, p in pins if not PARTS[c.ptype].get("passive") and is_output(c.ptype, p)]
            loads = [(c, p) for c, p in pins if (c, p) not in drivers]
            tri = [d for d in drivers if is_3state(d[0].ptype, d[1])]
            if len(drivers) > 1 and len(tri) != len(drivers):
                problems.append(f"net {net}: {len(drivers)} drivers, not all 3-state: "
                                + ", ".join(f"{c.label}.{p}" for c, p in drivers))
            if not drivers and net not in self.externals and net not in self.pulls and net not in self.keepers:
                problems.append(f"net {net}: no driver ({', '.join(f'{c.label}.{p}' for c, p in loads)})")
            if drivers and not loads and net not in self.externals:
                problems.append(f"net {net}: driven but unused")
        return problems

    # ---------------------------------------------------------------- reports
    def fanout(self):
        out = {}
        for net, pins in self.nets.items():
            if net in POWER:
                continue
            out[net] = sum(1 for c, p in pins if not PARTS[c.ptype].get("passive")
                           and not is_output(c.ptype, p))
        return out
