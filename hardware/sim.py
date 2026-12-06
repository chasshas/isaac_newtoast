"""Delta-cycle logic simulator for the netlists in this folder (zero delay per part, one delta per part).

Each part is evaluated from the net values of the previous delta; all outputs of a delta are committed
together. So a clock edge that reaches two registers through the same number of parts is seen by both before
either output changes, and a clock that arrives a part later than the data it samples shows up as a hold race
(the register sees the new data). Every clock in cpu.py is two parts after CLK for that reason.

Values: 0, 1, Z = 2 (no driver), X = 3 (unknown or contention). Pull resistors give a net their value when
no driver is enabled. Settled states are checked for bus contention (two enabled 3-state drivers).
"""
from parts import Z, X, PARTS

# 2-input truth tables over {0, 1, Z, X}: Z reads as X
def _tab(fn):
    t = []
    for a in range(4):
        for b in range(4):
            aa, bb = (a if a < 2 else None), (b if b < 2 else None)
            t.append(fn(aa, bb))
    return t


def _nand(a, b):
    if a == 0 or b == 0: return 1
    return 0 if a == 1 and b == 1 else X


def _nor(a, b):
    if a == 1 or b == 1: return 0
    return 1 if a == 0 and b == 0 else X


def _and(a, b):
    if a == 0 or b == 0: return 0
    return 1 if a == 1 and b == 1 else X


def _or(a, b):
    if a == 1 or b == 1: return 1
    return 0 if a == 0 and b == 0 else X


def _xor(a, b):
    return X if a is None or b is None else a ^ b


TABLES = {"nand": _tab(_nand), "nor": _tab(_nor), "and": _tab(_and), "or": _tab(_or), "xor": _tab(_xor)}
INV = [1, 0, X, X]


def word(vals):
    """bits (LSB first) -> int, or None if any bit is not 0/1."""
    w = 0
    for i, b in enumerate(vals):
        if b > 1:
            return None
        w |= b << i
    return w


class Model:
    """One package. ins/outs are net indices; eval(v) returns the output values (len(outs))."""
    seq = False

    def __init__(self, chip, idx):
        self.chip = chip
        self.p = {name: idx[net] for name, net in chip.conn.items()}
        self.ins, self.outs = [], []
        self.warn = []

    def pins(self, *names):
        return [self.p[n] for n in names]


def make_model(chip, idx, sim):
    t = chip.ptype
    P = PARTS[t]
    fn = P.get("fn")
    m = Model(chip, idx)
    p = m.p
    if fn in TABLES:
        tab = TABLES[fn]
        units = [(p[f"u{k}.A"], p[f"u{k}.B"]) for k in range(4)]
        m.ins = [n for u in units for n in u]
        m.outs = [p.get(f"u{k}.Y") for k in range(4)]
        m.eval = lambda v: [tab[v[a] * 4 + v[b]] for a, b in units]
    elif fn in ("nand3", "and3"):
        units = [(p[f"u{k}.A"], p[f"u{k}.B"], p[f"u{k}.C"]) for k in range(3)]
        m.ins = [n for u in units for n in u]
        m.outs = [p.get(f"u{k}.Y") for k in range(3)]
        if fn == "nand3":
            n3 = lambda a, b, c: 1 if 0 in (a, b, c) else (0 if a == b == c == 1 else X)
        else:
            n3 = lambda a, b, c: 0 if 0 in (a, b, c) else (1 if a == b == c == 1 else X)
        m.eval = lambda v: [n3(v[a], v[b], v[c]) for a, b, c in units]
    elif fn == "and4":
        units = [tuple(p[f"u{k}.{r}"] for r in "ABCD") for k in range(2)]
        m.ins = [n for u in units for n in u]
        m.outs = [p.get(f"u{k}.Y") for k in range(2)]
        a4 = lambda vals: 0 if 0 in vals else (1 if all(x == 1 for x in vals) else X)
        m.eval = lambda v: [a4([v[n] for n in u]) for u in units]
    elif t == "74HC125":
        units = [(p[f"u{k}.OE"], p[f"u{k}.A"]) for k in range(4)]
        m.ins = [n for u in units for n in u]
        m.outs = [p.get(f"u{k}.Y") for k in range(4)]
        m.tri = True
        m.eval = lambda v: [Z if v[oe] == 1 else (v[a] if v[oe] == 0 and v[a] < 2 else X) for oe, a in units]
    elif fn == "inv":
        units = [p[f"u{k}.A"] for k in range(6)]
        m.ins = units
        m.outs = [p.get(f"u{k}.Y") for k in range(6)]
        m.eval = lambda v: [INV[v[a]] for a in units]
    elif t == "74HC74":
        units = [tuple(p[f"u{k}.{r}"] for r in ("CLR", "D", "CLK", "PRE")) for k in range(2)]
        m.ins = [n for u in units for n in u]
        m.outs = [p.get(f"u{k}.{r}") for k in range(2) for r in ("Q", "nQ")]
        m.seq = True
        m.state = [sim.init_bit() for _ in range(2)]
        m.last = [X, X]

        def ev(v):
            out = []
            for k, (clr, d, clk, pre) in enumerate(units):
                c = v[clk]
                if m.last[k] == 0 and c == 1:
                    m.state[k] = v[d] if v[d] < 2 else sim.undef_bit()
                    if v[d] > 1 and sim.armed:
                        sim.error(f"{chip.ref} ({chip.units[k]}) clocked an undefined D")
                m.last[k] = c
                if v[clr] == 0:
                    m.state[k] = 0
                elif v[pre] == 0:
                    m.state[k] = 1
                q = m.state[k]
                out += [q, INV[q]]
            return out
        m.eval = ev
    elif t == "74HC139":
        units = [tuple(p[f"u{k}.{r}"] for r in ("G", "A", "B")) for k in range(2)]
        m.ins = [n for u in units for n in u]
        m.outs = [p.get(f"u{k}.Y{i}") for k in range(2) for i in range(4)]

        def ev(v):
            out = []
            for g, a, b in units:
                if v[g] == 1:
                    out += [1, 1, 1, 1]
                elif v[g] == 0 and v[a] < 2 and v[b] < 2:
                    s = v[a] | v[b] << 1
                    out += [0 if i == s else 1 for i in range(4)]
                else:
                    out += [X] * 4
            return out
        m.eval = ev
    elif t == "74HC153":
        sa, sb = p["A"], p["B"]
        units = [tuple(p[f"u{k}.{r}"] for r in ("G", "C0", "C1", "C2", "C3")) for k in range(2)]
        m.ins = [sa, sb] + [n for u in units for n in u]
        m.outs = [p.get(f"u{k}.Y") for k in range(2)]

        def ev(v):
            out = []
            for g, *c in units:
                if v[g] == 1:
                    out.append(0)
                elif v[g] == 0 and v[sa] < 2 and v[sb] < 2:
                    x = v[c[v[sa] | v[sb] << 1]]
                    out.append(x if x < 2 else X)
                else:
                    out.append(X)
            return out
        m.eval = ev
    elif t == "74HC157":
        s, g = p["S"], p["G"]
        units = [(p[f"u{k}.A"], p[f"u{k}.B"]) for k in range(4)]
        m.ins = [s, g] + [n for u in units for n in u]
        m.outs = [p.get(f"u{k}.Y") for k in range(4)]

        def ev(v):
            if v[g] == 1:
                return [0] * 4
            if v[g] != 0 or v[s] > 1:
                return [X] * 4
            return [v[u[v[s]]] if v[u[v[s]]] < 2 else X for u in units]
        m.eval = ev
    elif t == "74HC138":
        sel = m.pins("A", "B", "C")
        g1, g2a, g2b = m.pins("G1", "G2A", "G2B")
        m.ins = sel + [g1, g2a, g2b]
        m.outs = [p.get(f"Y{i}") for i in range(8)]

        def ev(v):
            if v[g1] == 0 or v[g2a] == 1 or v[g2b] == 1:
                return [1] * 8
            s = word([v[n] for n in sel])
            if v[g1] != 1 or v[g2a] != 0 or v[g2b] != 0 or s is None:
                return [X] * 8
            return [0 if i == s else 1 for i in range(8)]
        m.eval = ev
    elif t == "74HC151":
        sel = m.pins("A", "B", "C")
        data = [p[f"D{i}"] for i in range(8)]
        g = p["G"]
        m.ins = sel + data + [g]
        m.outs = [p.get("Y"), p.get("W")]

        def ev(v):
            if v[g] == 1:
                return [0, 1]
            s = word([v[n] for n in sel])
            if v[g] != 0 or s is None or v[data[s]] > 1:
                return [X, X]
            y = v[data[s]]
            return [y, 1 - y]
        m.eval = ev
    elif t == "74HC283":
        a = [p[f"A{i}"] for i in range(4)]
        b = [p[f"B{i}"] for i in range(4)]
        cin = p["CIN"]
        m.ins = a + b + [cin]
        m.outs = [p.get(f"S{i}") for i in range(4)] + [p.get("COUT")]

        def ev(v):
            x, y, c = word([v[n] for n in a]), word([v[n] for n in b]), v[cin]
            if x is None or y is None or c > 1:
                return [X] * 5
            s = x + y + c
            return [(s >> i) & 1 for i in range(5)]
        m.eval = ev
    elif t == "74HC574":
        d = [p[f"D{i}"] for i in range(8)]
        oe, clk = p["OE"], p["CLK"]
        m.ins = d + [oe, clk]
        m.outs = [p.get(f"Q{i}") for i in range(8)]
        m.seq = True
        m.state = [sim.init_bit() for _ in range(8)]
        m.last = [X]

        def ev(v):
            c = v[clk]
            if m.last[0] == 0 and c == 1:
                m.state = [v[n] if v[n] < 2 else sim.undef_bit() for n in d]
                if sim.armed and any(v[n] > 1 for n in d):
                    sim.error(f"{chip.ref} ({chip.label}) clocked an undefined input "
                              + "".join("01ZX"[v[n]] for n in reversed(d)))
            m.last[0] = c
            if v[oe] == 0:
                return list(m.state)
            return [Z] * 8 if v[oe] == 1 else [X] * 8
        m.eval = ev
    elif t == "74HC273":
        d = [p[f"D{i}"] for i in range(8)]
        clr, clk = p["CLR"], p["CLK"]
        m.ins = d + [clr, clk]
        m.outs = [p.get(f"Q{i}") for i in range(8)]
        m.seq = True
        m.state = [sim.init_bit() for _ in range(8)]
        m.last = [X]

        def ev(v):
            c = v[clk]
            if v[clr] == 0:
                m.state = [0] * 8
            elif v[clr] != 1:
                m.state = [X] * 8
            elif m.last[0] == 0 and c == 1:
                m.state = [v[n] if v[n] < 2 else sim.undef_bit() for n in d]
                if sim.armed and any(v[n] > 1 for n in d):
                    sim.error(f"{chip.ref} ({chip.label}) clocked an undefined input "
                              + "".join("01ZX"[v[n]] for n in reversed(d)))
            m.last[0] = c
            return list(m.state)
        m.eval = ev
    elif t in ("74HC245", "74HCT245"):
        a = [p[f"A{i}"] for i in range(8)]
        oe, dr = p["OE"], p["DIR"]
        m.ins = a + [oe, dr]
        m.outs = [p.get(f"B{i}") for i in range(8)]
        m.tri = True

        def ev(v):
            if v[oe] == 1:
                return [Z] * 8
            if v[oe] == 0 and v[dr] == 1:
                return [v[n] if v[n] < 2 else X for n in a]
            return [X] * 8
        m.eval = ev
    elif t == "74HC161":
        d = [p[f"D{i}"] for i in range(4)]
        clr, clk, ld, enp, ent = m.pins("CLR", "CLK", "LOAD", "ENP", "ENT")
        m.ins = d + [clr, clk, ld, enp, ent]
        m.outs = [p.get(f"Q{i}") for i in range(4)] + [p.get("RCO")]
        m.seq = True
        m.q = sim.init_word(4)
        m.last = [X]

        def ev(v):
            c = v[clk]
            if v[clr] == 0:
                m.q = 0
            elif m.last[0] == 0 and c == 1:
                if v[ld] == 0:
                    m.q = word([v[n] for n in d])
                elif v[ld] == 1 and v[enp] == 1 and v[ent] == 1:
                    m.q = None if m.q is None else (m.q + 1) & 15
                elif not (v[ld] == 1 and (v[enp] == 0 or v[ent] == 0)):
                    m.q = None
                if m.q is None and sim.armed:
                    sim.error(f"{chip.ref} ({chip.label}) counter undefined after a clock")
                elif m.q is None:
                    m.q = sim.init_word(4)
            m.last[0] = c
            if m.q is None:
                return [X] * 5
            rco = (1 if m.q == 15 else 0) if v[ent] == 1 else (0 if v[ent] == 0 else X)
            return [(m.q >> i) & 1 for i in range(4)] + [rco]
        m.eval = ev
    elif t == "74HC165":
        d = [p[f"P{i}"] for i in range(8)]
        ld, clk, inh, ser = m.pins("SHLD", "CLK", "CLKINH", "SER")
        m.ins = d + [ld, clk, inh, ser]
        m.outs = [p.get("QH"), p.get("nQH")]
        m.seq = True
        m.state = [sim.init_bit() for _ in range(8)]
        m.last = [X]

        def ev(v):
            c = v[clk]
            if v[ld] == 0:                      # asynchronous parallel load (SH/LD low)
                m.state = [v[n] if v[n] < 2 else sim.undef_bit() for n in d]
                if sim.armed and any(v[n] > 1 for n in d):
                    sim.error(f"{chip.ref} ({chip.label}) loaded an undefined input")
            elif v[ld] == 1 and m.last[0] == 0 and c == 1 and v[inh] == 0:
                s_in = v[ser] if v[ser] < 2 else sim.undef_bit()
                m.state = [s_in] + m.state[:7]  # shift toward QH (state[7] = QH)
            elif v[ld] != 1 and sim.armed:
                sim.error(f"{chip.ref} ({chip.label}) SH/LD undefined")
            m.last[0] = c
            q = m.state[7]
            return [q, INV[q]]
        m.eval = ev
    elif t == "74HC193":
        d = [p[f"D{i}"] for i in range(4)]
        up, dn, ld, clr = m.pins("UP", "DOWN", "LOAD", "CLR")
        m.ins = d + [up, dn, ld, clr]
        m.outs = [p.get(f"Q{i}") for i in range(4)] + [p.get("CO"), p.get("BO")]
        m.seq = True
        m.q = sim.init_word(4)
        m.last = [X, X]

        def ev(v):
            u, w = v[up], v[dn]
            if v[clr] == 1:
                m.q = 0
            elif v[ld] == 0:
                m.q = word([v[n] for n in d])
            elif m.last[0] == 0 and u == 1 and w == 1:
                m.q = None if m.q is None else (m.q + 1) & 15
            elif m.last[1] == 0 and w == 1 and u == 1:
                m.q = None if m.q is None else (m.q - 1) & 15
            m.last = [u, w]
            if m.q is None and not sim.armed:
                m.q = sim.init_word(4)
            if m.q is None:
                return [X] * 6
            co = 0 if (u == 0 and m.q == 15) else 1
            bo = 0 if (w == 0 and m.q == 0) else 1
            return [(m.q >> i) & 1 for i in range(4)] + [co, bo]
        m.eval = ev
    elif t in ("SST39SF010A", "CS18LV02565"):
        nadr = 17 if t == "SST39SF010A" else 15
        adr = [p[f"A{i}"] for i in range(nadr)]
        dq = [p[f"DQ{i}"] for i in range(8)]
        ce, oe, we = m.pins("CE", "OE", "WE")
        m.ins = adr + [ce, oe, we] + (dq if t == "CS18LV02565" else [])
        m.outs = dq
        m.tri = True
        m.mem = sim.memory(chip)
        m.last = [X]
        m.writes = 0

        def ev(v):
            a = word([v[n] for n in adr])
            w = v[we]
            if t == "CS18LV02565":
                if m.last[0] == 0 and w == 1 and v[ce] == 0:      # write ends on the rising edge of /WE
                    x = word([v[n] for n in dq])
                    if a is None or x is None:
                        sim.error(f"{chip.ref} RAM write with undefined address or data")
                    else:
                        m.mem[a] = x
                        m.writes += 1
                if w == 0 and v[oe] == 0 and v[ce] == 0:
                    sim.error(f"{chip.ref} RAM /WE and /OE low together")
            m.last[0] = w
            if v[ce] == 1 or v[oe] == 1 or w == 0:
                return [Z] * 8
            if v[ce] != 0 or v[oe] != 0 or a is None:
                return [X] * 8
            x = m.mem[a]
            return [(x >> i) & 1 for i in range(8)]
        m.eval = ev
    else:
        raise ValueError(f"no model for {t}")
    return m


class PortDevice:
    """Test stand-in for the I/O boards: drives the data bus when /PRk is low, logs /PWk rising edges.
    read(k) gets the index of the read strobe (the netlist has /PR0-/PR7: port k and k + 8)."""
    def __init__(self, sim, read, write):
        idx = sim.idx
        self.chip = None
        self.pr = [idx[f"nPR{k}"] for k in range(16) if f"nPR{k}" in idx]
        self.pw = [idx[f"nPW{k}"] for k in range(16)]
        self.db = [idx[f"DB{i}"] for i in range(8)]
        self.ins = self.pr + self.pw + self.db
        self.outs = self.db
        self.tri = True
        self.seq = False
        self.read, self.write = read, write
        self.last = [1] * len(self.pw)
        self.sim = sim

    def eval(self, v):
        for k, n in enumerate(self.pw):
            if self.last[k] == 0 and v[n] == 1:
                x = word([v[i] for i in self.db])
                if x is None:
                    self.sim.error(f"port write {k:#x} with undefined data")
                self.write(k, x)
            self.last[k] = v[n]
        sel = [k for k, n in enumerate(self.pr) if v[n] == 0]
        if len(sel) > 1:
            self.sim.error(f"two port reads selected: {sel}")
        if sel:
            x = self.read(sel[0]) & 0xFF
            return [(x >> i) & 1 for i in range(8)]
        return [Z] * 8


class Sim:
    def __init__(self, design, memories, rng=None, max_deltas=200):
        self.d = design
        self.rng = rng
        self.memories = memories
        self.errors = []
        self.armed = False
        nets = [n for n in design.nets if n is not None]
        self.idx = {n: i for i, n in enumerate(nets)}
        self.names = nets
        self.v = [X] * len(nets)
        self.pull = [None] * len(nets)
        for n, dirn in design.pulls.items():
            self.pull[self.idx[n]] = 1 if dirn == "up" else 0
        self.models = []
        for c in design.chips:
            if PARTS[c.ptype].get("passive"):
                continue
            self.models.append(make_model(c, self.idx, self))
        self.by_label = {m.chip.label: m for m in self.models}
        self.max_deltas = max_deltas
        self.keep = {self.idx[n] for n in getattr(design, "keepers", {}) if n in self.idx}
        self.fixed = {self.idx["VCC"]: 1, self.idx["GND"]: 0}
        self.now = 0              # time stamp for traces (set by the test bench; the simulator has no delays)
        self.trace = {}           # net index -> [(now, value)], every change of a watched net
        self._index()

    def add(self, model):
        self.models.append(model)
        self._index()

    def _index(self):
        n = len(self.names)
        self.loads = [[] for _ in range(n)]
        self.drivers = [[] for _ in range(n)]
        for mi, m in enumerate(self.models):
            for net in set(m.ins):
                self.loads[net].append(mi)
            for slot, net in enumerate(m.outs):
                if net is not None:
                    self.drivers[net].append((mi, slot))
        self.outv = [[Z] * len(m.outs) for m in self.models]
        for net in range(n):
            self.v[net] = self.resolve(net)
        for net, val in self.fixed.items():
            self.v[net] = val

    # ------------------------------------------------------------------ helpers for models
    def init_bit(self):
        return self.rng.randrange(2) if self.rng else 0

    def undef_bit(self):
        """Value clocked from an undefined input: random before reset release (power-up), X after."""
        return X if self.armed else self.init_bit()

    def init_word(self, bits):
        return self.rng.randrange(1 << bits) if self.rng else 0

    def memory(self, chip):
        return self.memories[chip.rom or chip.label]

    def error(self, msg):
        if len(self.errors) < 200:
            self.errors.append(f"[step {getattr(self, 'step_no', '?')}] {msg}")

    # ------------------------------------------------------------------ evaluation
    def resolve(self, net):
        vals = [self.outv[mi][slot] for mi, slot in self.drivers[net]]
        act = [x for x in vals if x != Z]
        if not act:
            if self.pull[net] is not None:
                return self.pull[net]
            return self.v[net] if net in self.keep and self.v[net] < 2 else Z
        if len(act) == 1:
            return act[0]
        return X

    def watch(self, name):
        """Record every change of net `name` as (now, value) in self.trace[index]; returns that list."""
        return self.trace.setdefault(self.idx[name], [])

    def set(self, name, val):
        net = self.idx[name]
        self.fixed[net] = val
        if net in self.trace and self.v[net] != val:
            self.trace[net].append((self.now, val))
        self.v[net] = val
        self.settle([net])

    def settle(self, changed=None, full=False):
        if full:
            todo = set(range(len(self.models)))
        else:
            todo = set()
            for net in changed:
                todo.update(self.loads[net])
        deltas = 0
        while todo:
            deltas += 1
            if deltas > self.max_deltas:
                self.error("no settle (oscillation?)")
                break
            v = self.v
            touched = set()
            for mi in todo:
                m = self.models[mi]
                new = m.eval(v)
                old = self.outv[mi]
                if new != old:
                    for slot, (a, b) in enumerate(zip(new, old)):
                        if a != b and m.outs[slot] is not None:
                            touched.add(m.outs[slot])
                    self.outv[mi] = new
            todo = set()
            for net in touched:
                if net in self.fixed:
                    continue
                nv = self.resolve(net)
                if nv != v[net]:
                    v[net] = nv
                    todo.update(self.loads[net])
                    if net in self.trace:
                        self.trace[net].append((self.now, nv))
        return deltas

    def contention(self):
        """Nets with two or more enabled drivers in the settled state."""
        out = []
        for net, drv in enumerate(self.drivers):
            act = [(mi, s) for mi, s in drv if self.outv[mi][s] != Z]
            if len(act) > 1:
                out.append((self.names[net], [self.models[mi].chip.label if self.models[mi].chip else "port device"
                                              for mi, _ in act]))
        return out

    def get(self, name):
        return self.v[self.idx[name]]

    def word(self, names):
        return word([self.v[self.idx[n]] for n in names])
