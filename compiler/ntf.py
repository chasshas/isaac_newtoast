#!/usr/bin/env python3
"""NTF: a Fortran-subset compiler for the Isaac Newtoast 8-bit CPU.

Usage: python3 compiler/ntf.py prog.f90 -o build/prog.asm [--run] [--max-steps N]
Output is assembly source for isaac_newtoast.py. See FORTRAN.md for the language.
Layout of this file: lexer, parser, declarations/sema, code generator, peephole,
branch relaxation + assembling, CLI.
"""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class NtfError(Exception):
    def __init__(self, msg, line=0, col=0):
        super().__init__(msg)
        self.msg, self.line, self.col = msg, line, col

    def fmt(self, fname="<input>"):
        return f"{fname}:{self.line}:{self.col}: error: {self.msg}"


class Node:
    def __init__(self, k, line=0, col=0, **kw):
        self.k, self.line, self.col = k, line, col
        self.__dict__.update(kw)

    def __repr__(self):
        d = {a: b for a, b in self.__dict__.items() if a not in ("line", "col")}
        return f"Node({d})"


def err(msg, node_or_tok=None, line=0, col=0):
    if node_or_tok is not None:
        if isinstance(node_or_tok, tuple):
            line, col = node_or_tok[2], node_or_tok[3]
        else:
            line, col = node_or_tok.line, node_or_tok.col
    raise NtfError(msg, line, col)


# =====================================================================
# Lexer
# =====================================================================
DOT_OPS = {"EQ", "NE", "LT", "LE", "GT", "GE", "AND", "OR", "NOT", "EQV", "NEQV", "TRUE", "FALSE"}
ASM_START = re.compile(r"^\s*(\d+\s+)?ASM\s*(!.*)?$", re.I)
ASM_END = re.compile(r"^\s*END\s*ASM\s*(!.*)?$", re.I)


def tokenize_line(text, lineno):
    """Tokens of one physical line: (kind, value, line, col). kinds: int id str op dot."""
    toks, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        col = i + 1
        if c in " \t\r":
            i += 1
        elif c == "!":
            break
        elif c.isalpha() or c == "_":
            j = i
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            toks.append(("id", text[i:j].upper(), lineno, col))
            i = j
        elif c.isdigit():
            m = re.match(r"0[xX][0-9A-Fa-f]+|0[bB][01]+|\d+", text[i:])
            s = m.group(0)
            j = i + len(s)
            rest = text[j:]
            if rest[:1] == "." and not re.match(r"\.[A-Za-z]+\.", rest) or re.match(r"[eEdD][+-]?\d", rest) \
                    and not s.lower().startswith("0x"):
                err("REAL constants are not supported (integer types only)", line=lineno, col=col)
            if rest[:1] == "_":
                err("kind suffixes are not supported", line=lineno, col=col)
            v = int(s, 16) if s[:2].lower() == "0x" else int(s, 2) if s[:2].lower() == "0b" else int(s)
            toks.append(("int", v, lineno, col))
            i = j
        elif c in "'\"":
            j, buf = i + 1, []
            while True:
                if j >= n:
                    err("unterminated string literal", line=lineno, col=col)
                if text[j] == c:
                    if j + 1 < n and text[j + 1] == c:
                        buf.append(c)
                        j += 2
                        continue
                    break
                buf.append(text[j])
                j += 1
            toks.append(("str", "".join(buf), lineno, col))
            i = j + 1
        elif c == ".":
            m = re.match(r"\.([A-Za-z]+)\.", text[i:])
            if m and m.group(1).upper() in DOT_OPS:
                toks.append(("dot", m.group(1).upper(), lineno, col))
                i += len(m.group(0))
            elif i + 1 < n and text[i + 1].isdigit():
                err("REAL constants are not supported (integer types only)", line=lineno, col=col)
            else:
                err(f"unknown dot operator near {text[i:i + 6]!r}", line=lineno, col=col)
        else:
            two = text[i:i + 2]
            if two in ("==", "/=", "<=", ">=", "::", "**"):
                toks.append(("op", two, lineno, col))
                i += 2
            elif c in "+-*/(),=:<>%&":
                toks.append(("op", c, lineno, col))
                i += 1
            else:
                err(f"unexpected character {c!r}", line=lineno, col=col)
    return toks


def split_lines(src):
    """Logical lines: ('toks', tokens, lineno) or ('asm', [raw lines], lineno)."""
    out, phys = [], src.splitlines()
    i, cur, cur_ln = 0, [], 0
    while i < len(phys):
        text, ln = phys[i], i + 1
        i += 1
        if not cur and ASM_START.match(text):
            block = []
            while i < len(phys) and not ASM_END.match(phys[i]):
                block.append(phys[i])
                i += 1
            if i >= len(phys):
                err("ASM block without END ASM", line=ln, col=1)
            i += 1
            out.append(("asm", block, ln))
            continue
        toks = tokenize_line(text, ln)
        if cur and toks and toks[0][:2] == ("op", "&"):
            toks = toks[1:]
        if toks and toks[-1][:2] == ("op", "&"):
            cur.extend(toks[:-1])
            cur_ln = cur_ln or ln
            continue
        cur.extend(toks)
        if cur:
            out.append(("toks", cur, cur_ln or ln))
        cur, cur_ln = [], 0
    if cur:
        out.append(("toks", cur, cur_ln))
    return out


# =====================================================================
# Parser
# =====================================================================
TYPE_KW = {"INTEGER", "BYTE", "LOGICAL", "REAL", "DOUBLE", "COMPLEX", "CHARACTER"}
DECL_KW = TYPE_KW | {"PARAMETER", "DATA", "POINTER", "COMMON", "IMPLICIT", "USE", "DIMENSION", "SAVE", "EXTERNAL"}
REL = {"==": "EQ", "/=": "NE", "<": "LT", "<=": "LE", ">": "GT", ">=": "GE"}


class TS:
    """Token stream for one statement."""

    def __init__(self, toks, line):
        self.t, self.i, self.line = toks, 0, line

    def peek(self, k=0):
        return self.t[self.i + k] if self.i + k < len(self.t) else ("eol", None, self.line, 0)

    def next(self):
        tk = self.peek()
        self.i += 1
        return tk

    def at_end(self):
        return self.i >= len(self.t)

    def is_op(self, v, k=0):
        tk = self.peek(k)
        return tk[0] == "op" and tk[1] == v

    def is_id(self, v, k=0):
        tk = self.peek(k)
        return tk[0] == "id" and tk[1] == v

    def accept_op(self, v):
        if self.is_op(v):
            return self.next()
        return None

    def accept_id(self, v):
        if self.is_id(v):
            return self.next()
        return None

    def expect_op(self, v):
        if not self.is_op(v):
            tk = self.peek()
            err(f"expected '{v}', found {self.describe(tk)}", tk if tk[0] != "eol" else None,
                self.line, tk[3] or (self.t[-1][3] + 1 if self.t else 1))
        return self.next()

    def expect_id(self, v=None):
        tk = self.peek()
        if tk[0] != "id" or (v and tk[1] != v):
            err(f"expected {v or 'a name'}, found {self.describe(tk)}", tk if tk[0] != "eol" else None,
                self.line, (self.t[-1][3] + 1) if self.t else 1)
        return self.next()

    def expect_end(self):
        if not self.at_end():
            tk = self.peek()
            err(f"unexpected {self.describe(tk)} at end of statement", tk)

    @staticmethod
    def describe(tk):
        return "end of statement" if tk[0] == "eol" else f"'{tk[1]}'"


class Parser:
    def __init__(self, src):
        self.lines = split_lines(src)
        self.i = 0
        self.closed_label = None

    # ---- line access
    def more(self):
        return self.i < len(self.lines)

    def cur(self):
        return self.lines[self.i]

    def take_stmt(self):
        """Next logical line -> (label, TS) or ('asm', block, ln)."""
        kind, a, ln = self.lines[self.i]
        self.i += 1
        if kind == "asm":
            return None, Node("asm", ln, 1, lines=a)
        toks = a
        label = None
        if toks and toks[0][0] == "int" and len(toks) > 1:
            label = toks[0][1]
            toks = toks[1:]
        return label, TS(toks, ln)

    def kw_of(self, ts):
        """Normalised statement keyword (two-word forms joined) or None for assignments/others."""
        a = ts.peek()
        if a[0] != "id":
            return None
        b = ts.peek(1)
        if b[0] == "op" and b[1] == "=":
            return None            # assignment to a scalar named like a keyword
        w = a[1]
        if w == "END" and b[0] == "id" and b[1] in ("IF", "DO", "SELECT", "PROGRAM", "SUBROUTINE", "FUNCTION",
                                                    "MODULE", "ASM"):
            return "END" + b[1]
        if w == "ELSE" and b[0] == "id" and b[1] == "IF":
            return "ELSEIF"
        if w == "DO" and b[0] == "id" and b[1] == "WHILE":
            return "DOWHILE"
        if w == "SELECT" and b[0] == "id" and b[1] == "CASE":
            return "SELECTCASE"
        if w in ("DOUBLE",) and b[0] == "id" and b[1] == "PRECISION":
            return "DOUBLE"
        if w == "GO" and b[0] == "id" and b[1] == "TO":
            return "GOTO"
        return w

    # ---- program units
    def parse_file(self):
        units = []
        while self.more():
            units.append(self.parse_unit())
        if not units:
            err("empty source", line=1, col=1)
        return units

    def parse_unit(self):
        label, ts = self.take_stmt()
        if isinstance(ts, Node):
            err("ASM block outside a program unit", ts)
        first = ts.peek()
        rtype = None
        # optional type prefix for functions
        if first[0] == "id" and first[1] in ("INTEGER", "BYTE", "LOGICAL", "REAL", "DOUBLE", "COMPLEX", "CHARACTER"):
            save = ts.i
            tspec = self.parse_type_spec(ts)
            if ts.is_id("FUNCTION"):
                rtype = tspec
            else:
                ts.i = save
                err("expected PROGRAM, SUBROUTINE, FUNCTION or MODULE", first)
        w = ts.next()
        if w[0] != "id" or w[1] not in ("PROGRAM", "SUBROUTINE", "FUNCTION", "MODULE"):
            err("expected PROGRAM, SUBROUTINE, FUNCTION or MODULE", w)
        kind = w[1].lower()
        name = ts.expect_id()
        args = []
        if kind in ("subroutine", "function"):
            if ts.accept_op("("):
                if not ts.is_op(")"):
                    while True:
                        args.append(ts.expect_id()[1])
                        if not ts.accept_op(","):
                            break
                ts.expect_op(")")
        ts.expect_end()
        unit = Node("unit", name[2], name[3], kind=kind, name=name[1], args=args, rtype=rtype, decls=[], body=[])
        # declaration part
        while self.more():
            kind0, a0, ln0 = self.cur()
            if kind0 == "asm":
                break
            save_i = self.i
            label, ts = self.take_stmt()
            kw = self.kw_of(ts)
            if kw in DECL_KW and not (kw == "DATA" and False):
                unit.decls.append(self.parse_decl(ts, kw))
            else:
                self.i = save_i
                break
        endkw = "END" + w[1]
        unit.body = self.parse_block({"END", endkw, "CONTAINS"} if kind == "program" else {"END", endkw})
        if self.term_kw == "CONTAINS":
            self.contains = True
            units = []
            # subprograms follow until END PROGRAM
            while True:
                if not self.more():
                    err("missing END PROGRAM", line=unit.line, col=1)
                kind1, a1, ln1 = self.cur()
                if kind1 == "toks" and len(a1) >= 2 and a1[0][1] == "END" and a1[1][1] in ("PROGRAM",):
                    self.i += 1
                    break
                if kind1 == "toks" and a1[0][1] == "END" and len(a1) == 1:
                    self.i += 1
                    break
                units.append(self.parse_unit())
            unit.internal = units
        return unit

    def parse_block(self, terms, endlabel=None):
        """Statements until a terminator keyword (consumed; kept in self.term_*)."""
        stmts = []
        while True:
            if not self.more():
                err("unexpected end of file (missing END?)", line=self.lines[-1][2] if self.lines else 1, col=1)
            label, ts = self.take_stmt()
            if isinstance(ts, Node):
                stmts.append(ts)
                continue
            if ts.at_end():
                continue
            kw = self.kw_of(ts)
            if kw in terms:
                self.term_kw, self.term_ts, self.term_label = kw, ts, label
                return stmts
            st = self.parse_stmt(ts, kw, label)
            st.label = label
            stmts.append(st)
            if endlabel is not None and (label == endlabel or self.closed_label == endlabel):
                self.term_kw = "LABEL"
                return stmts

    # ---- declarations
    def parse_type_spec(self, ts):
        w = ts.next()
        t = w[1]
        if t in ("REAL", "DOUBLE", "COMPLEX"):
            err(f"{t} is not supported (integer types only: INTEGER*1, BYTE, INTEGER*2, LOGICAL)", w)
        if t == "CHARACTER":
            err("CHARACTER variables are not supported (use string literals in PRINT/DATA/CALL PUTS)", w)
        size = None
        if ts.accept_op("*"):
            n = ts.next()
            if n[0] != "int" or n[1] not in (1, 2):
                err("only INTEGER*1 and INTEGER*2 are supported", n)
            size = n[1]
        if t == "INTEGER":
            return "I1" if size == 1 else "I2"
        if t == "BYTE":
            return "U1"
        if t == "LOGICAL":
            return "L"
        err(f"bad type {t}", w)

    def parse_decl(self, ts, kw):
        w = ts.peek()
        d = Node("decl", w[2], w[3], what=kw)
        if kw in TYPE_KW:
            d.ty = self.parse_type_spec(ts)
            d.attrs = {}
            while ts.accept_op(","):
                a = ts.expect_id()
                an = a[1]
                if an in ("PARAMETER", "FAST", "SAVE"):
                    d.attrs[an] = True
                elif an in ("AT", "PORT"):
                    ts.expect_op("(")
                    d.attrs[an] = self.parse_expr(ts)
                    ts.expect_op(")")
                elif an == "INTENT":
                    ts.expect_op("(")
                    ts.expect_id()
                    ts.expect_op(")")
                elif an == "DIMENSION":
                    ts.expect_op("(")
                    d.attrs["DIMENSION"] = self.parse_dims(ts)
                else:
                    err(f"unknown attribute {an}", a)
            ts.accept_op("::")
            d.ents = []
            while True:
                nm = ts.expect_id()
                dims = None
                if ts.accept_op("("):
                    dims = self.parse_dims(ts)
                init = None
                if ts.accept_op("="):
                    init = self.parse_expr(ts)
                d.ents.append((nm[1], dims, init, nm))
                if not ts.accept_op(","):
                    break
            ts.expect_end()
        elif kw == "PARAMETER":
            ts.next()
            ts.expect_op("(")
            d.items = []
            while True:
                nm = ts.expect_id()
                ts.expect_op("=")
                d.items.append((nm[1], self.parse_expr(ts), nm))
                if not ts.accept_op(","):
                    break
            ts.expect_op(")")
            ts.expect_end()
        elif kw == "DATA":
            ts.next()
            d.items = []
            while True:
                nm = ts.expect_id()
                idx = None
                if ts.accept_op("("):
                    idx = self.parse_args(ts)
                ts.expect_op("/")
                vals = []
                while True:
                    # [repeat *] constant
                    e = self.parse_expr(ts, no_slash=True)
                    rep = 1
                    if ts.accept_op("*"):
                        rep = e
                        e = self.parse_expr(ts, no_slash=True)
                    vals.append((rep, e))
                    if not ts.accept_op(","):
                        break
                ts.expect_op("/")
                d.items.append((nm[1], idx, vals, nm))
                ts.accept_op(",")
                if ts.at_end():
                    break
        elif kw == "POINTER":
            ts.next()
            d.items = []
            while True:
                ts.expect_op("(")
                p = ts.expect_id()
                ts.expect_op(",")
                b = ts.expect_id()
                ts.expect_op(")")
                d.items.append((p[1], b[1], p))
                if not ts.accept_op(","):
                    break
            ts.expect_end()
        elif kw == "COMMON":
            ts.next()
            ts.expect_op("/")
            blk = ts.expect_id()
            ts.expect_op("/")
            d.block = blk[1]
            d.names = []
            while True:
                nm = ts.expect_id()
                dims = None
                if ts.accept_op("("):
                    dims = self.parse_dims(ts)
                d.names.append((nm[1], dims, nm))
                if not ts.accept_op(","):
                    break
            ts.expect_end()
        elif kw == "IMPLICIT":
            ts.next()
            ts.expect_id("NONE")
            ts.expect_end()
        elif kw == "USE":
            ts.next()
            d.module = ts.expect_id()[1]
            ts.expect_end()
        elif kw == "DIMENSION":
            ts.next()
            d.names = []
            while True:
                nm = ts.expect_id()
                ts.expect_op("(")
                d.names.append((nm[1], self.parse_dims(ts), nm))
                if not ts.accept_op(","):
                    break
        elif kw in ("SAVE", "EXTERNAL"):
            while not ts.at_end():
                ts.next()
        else:
            err(f"unsupported declaration {kw}", w)
        return d

    def parse_dims(self, ts):
        dims = []
        while True:
            if ts.accept_op("*"):
                dims.append((None, None))
            else:
                a = self.parse_expr(ts)
                if ts.accept_op(":"):
                    if ts.accept_op("*"):
                        dims.append((a, None))
                    else:
                        dims.append((a, self.parse_expr(ts)))
                else:
                    dims.append((None, a))
            if not ts.accept_op(","):
                break
        ts.expect_op(")")
        if len(dims) > 2:
            err("only 1-D and 2-D arrays are supported", ts.peek())
        return dims

    # ---- executable statements
    def parse_stmt(self, ts, kw, label):
        tk = ts.peek()
        if kw is None or kw not in STMT_KW:
            if kw in DECL_KW and not ts.is_op("=", 1) and not ts.is_op("(", 1):
                err("declaration after executable statements", tk)
            if kw in ("ELSE", "ELSEIF", "ENDIF", "ENDDO", "CASE", "ENDSELECT", "END"):
                err(f"{kw} without matching block start", tk)
            return self.parse_assign(ts)
        ts.next()
        if kw in ("DOWHILE", "SELECTCASE"):
            ts.next()
        if kw == "GOTO" and ts.is_id("TO"):
            ts.next()
        return getattr(self, "st_" + kw.lower())(ts, label, tk)

    def parse_assign(self, ts):
        tk = ts.peek()
        target = self.parse_primary(ts)
        if target.k not in ("ref", "var"):
            err("invalid assignment target", tk)
        ts.expect_op("=")
        e = self.parse_expr(ts)
        ts.expect_end()
        return Node("assign", tk[2], tk[3], target=target, expr=e)

    def st_continue(self, ts, label, tk):
        ts.expect_end()
        return Node("continue", tk[2], tk[3])

    def st_goto(self, ts, label, tk):
        n = ts.next()
        if n[0] != "int":
            err("GOTO needs a numeric label", n)
        ts.expect_end()
        return Node("goto", tk[2], tk[3], target=n[1])

    def st_exit(self, ts, label, tk):
        ts.expect_end()
        return Node("exit", tk[2], tk[3])

    def st_cycle(self, ts, label, tk):
        ts.expect_end()
        return Node("cycle", tk[2], tk[3])

    def st_return(self, ts, label, tk):
        ts.expect_end()
        return Node("return", tk[2], tk[3])

    def st_stop(self, ts, label, tk):
        while not ts.at_end():
            ts.next()
        return Node("stop", tk[2], tk[3])

    def st_call(self, ts, label, tk):
        nm = ts.expect_id()
        args = []
        if ts.accept_op("("):
            if not ts.is_op(")"):
                args = self.parse_args(ts)
            ts.expect_op(")")
        ts.expect_end()
        return Node("call", tk[2], tk[3], name=nm[1], args=args)

    def st_print(self, ts, label, tk):
        if not ts.accept_op("*"):
            err("only PRINT *, ... is supported", ts.peek())
        items = []
        if ts.accept_op(","):
            while True:
                items.append(self.parse_expr(ts))
                if not ts.accept_op(","):
                    break
        ts.expect_end()
        return Node("print", tk[2], tk[3], items=items)

    def st_asm(self, ts, label, tk):
        s = ts.next()
        if s[0] != "str":
            err("ASM needs a string literal (or an ASM ... END ASM block)", s)
        ts.expect_end()
        return Node("asm", tk[2], tk[3], lines=[s[1]])

    def st_if(self, ts, label, tk):
        ts.expect_op("(")
        cond = self.parse_expr(ts)
        ts.expect_op(")")
        if ts.is_id("THEN"):
            ts.next()
            ts.expect_end()
            node = Node("if", tk[2], tk[3], arms=[], els=None)
            body = self.parse_block({"ELSEIF", "ELSE", "ENDIF"})
            node.arms.append((cond, body))
            while True:
                kw = self.term_kw
                if kw == "ELSEIF":
                    t2 = self.term_ts
                    t2.next()
                    if t2.is_id("IF"):
                        t2.next()
                    t2.expect_op("(")
                    c2 = self.parse_expr(t2)
                    t2.expect_op(")")
                    t2.expect_id("THEN")
                    t2.expect_end()
                    b2 = self.parse_block({"ELSEIF", "ELSE", "ENDIF"})
                    node.arms.append((c2, b2))
                elif kw == "ELSE":
                    node.els = self.parse_block({"ENDIF"})
                    break
                else:
                    break
            return node
        # logical IF
        k2 = self.kw_of(ts)
        inner = self.parse_stmt(ts, k2, None)
        inner.label = None
        return Node("if", tk[2], tk[3], arms=[(cond, [inner])], els=None)

    def st_do(self, ts, label, tk):
        endlabel = None
        if ts.at_end():
            node = Node("dowhile", tk[2], tk[3], cond=None, body=[])
            node.body = self.parse_block({"ENDDO"})
            return node
        if ts.peek()[0] == "int":
            endlabel = ts.next()[1]
        v = ts.expect_id()
        ts.expect_op("=")
        a = self.parse_expr(ts)
        ts.expect_op(",")
        b = self.parse_expr(ts)
        step = None
        if ts.accept_op(","):
            step = self.parse_expr(ts)
        ts.expect_end()
        node = Node("do", tk[2], tk[3], var=v[1], vtok=v, a=a, b=b, step=step, body=[])
        if endlabel is not None:
            self.closed_label = None
            node.body = self.parse_block(set(), endlabel=endlabel)
            self.closed_label = endlabel
        else:
            node.body = self.parse_block({"ENDDO"})
            self.closed_label = None
        return node

    def st_dowhile(self, ts, label, tk):
        ts.expect_op("(")
        cond = self.parse_expr(ts)
        ts.expect_op(")")
        ts.expect_end()
        node = Node("dowhile", tk[2], tk[3], cond=cond, body=[])
        node.body = self.parse_block({"ENDDO"})
        return node

    def st_selectcase(self, ts, label, tk):
        ts.expect_op("(")
        sel = self.parse_expr(ts)
        ts.expect_op(")")
        ts.expect_end()
        node = Node("select", tk[2], tk[3], sel=sel, cases=[])
        # skip to first CASE
        label2, t2 = self.take_stmt()
        while True:
            kw = self.kw_of(t2)
            if kw == "ENDSELECT":
                break
            if kw != "CASE":
                err("expected CASE or END SELECT", t2.peek())
            t2.next()
            items = None
            if t2.is_id("DEFAULT"):
                t2.next()
            else:
                t2.expect_op("(")
                items = []
                while True:
                    lo = hi = None
                    if t2.is_op(":"):
                        t2.next()
                        hi = self.parse_expr(t2)
                    else:
                        lo = self.parse_expr(t2)
                        if t2.accept_op(":"):
                            if t2.is_op(",") or t2.is_op(")"):
                                hi = None
                                items.append(("range", lo, None))
                                if not t2.accept_op(","):
                                    break
                                continue
                            hi = self.parse_expr(t2)
                            items.append(("range", lo, hi))
                            if not t2.accept_op(","):
                                break
                            continue
                        items.append(("val", lo, None))
                        if not t2.accept_op(","):
                            break
                        continue
                    items.append(("range", None, hi))
                    if not t2.accept_op(","):
                        break
                t2.expect_op(")")
            t2.expect_end()
            body = self.parse_block({"CASE", "ENDSELECT"})
            node.cases.append((items, body))
            if self.term_kw == "ENDSELECT":
                break
            t2 = self.term_ts
        return node

    # ---- expressions
    def parse_args(self, ts):
        args = []
        while True:
            args.append(self.parse_expr(ts))
            if not ts.accept_op(","):
                break
        return args

    no_slash = False

    def parse_expr(self, ts, no_slash=False):
        old = self.no_slash
        self.no_slash = no_slash
        try:
            return self.p_equiv(ts)
        finally:
            self.no_slash = old

    def p_equiv(self, ts):
        a = self.p_or(ts)
        while ts.peek()[0] == "dot" and ts.peek()[1] in ("EQV", "NEQV"):
            op = ts.next()
            b = self.p_or(ts)
            a = Node("bin", op[2], op[3], op=op[1], a=a, b=b)
        return a

    def p_or(self, ts):
        a = self.p_and(ts)
        while ts.peek()[0] == "dot" and ts.peek()[1] == "OR":
            op = ts.next()
            a = Node("bin", op[2], op[3], op="OR", a=a, b=self.p_and(ts))
        return a

    def p_and(self, ts):
        a = self.p_not(ts)
        while ts.peek()[0] == "dot" and ts.peek()[1] == "AND":
            op = ts.next()
            a = Node("bin", op[2], op[3], op="AND", a=a, b=self.p_not(ts))
        return a

    def p_not(self, ts):
        if ts.peek()[0] == "dot" and ts.peek()[1] == "NOT":
            op = ts.next()
            return Node("un", op[2], op[3], op="NOT", a=self.p_not(ts))
        return self.p_rel(ts)

    def p_rel(self, ts):
        a = self.p_add(ts)
        tk = ts.peek()
        if tk[0] == "op" and tk[1] in REL:
            ts.next()
            return Node("bin", tk[2], tk[3], op=REL[tk[1]], a=a, b=self.p_add(ts))
        if tk[0] == "dot" and tk[1] in ("EQ", "NE", "LT", "LE", "GT", "GE"):
            ts.next()
            return Node("bin", tk[2], tk[3], op=tk[1], a=a, b=self.p_add(ts))
        return a

    def p_add(self, ts):
        tk = ts.peek()
        if tk[0] == "op" and tk[1] in "+-":
            ts.next()
            a = self.p_term(ts)
            if tk[1] == "-":
                a = Node("un", tk[2], tk[3], op="NEG", a=a)
        else:
            a = self.p_term(ts)
        while ts.peek()[0] == "op" and ts.peek()[1] in ("+", "-"):
            op = ts.next()
            a = Node("bin", op[2], op[3], op=op[1], a=a, b=self.p_term(ts))
        return a

    def p_term(self, ts):
        a = self.p_factor(ts)
        while ts.peek()[0] == "op" and ts.peek()[1] in ("*", "/") and not self.no_slash:
            op = ts.next()
            a = Node("bin", op[2], op[3], op=op[1], a=a, b=self.p_factor(ts))
        return a

    def p_factor(self, ts):
        a = self.parse_primary(ts)
        if ts.is_op("**"):
            err("the ** operator is not supported", ts.peek())
        return a

    def parse_primary(self, ts):
        tk = ts.next()
        k, v, ln, col = tk
        if k == "int":
            return Node("num", ln, col, v=v)
        if k == "str":
            return Node("str", ln, col, v=v)
        if k == "dot" and v in ("TRUE", "FALSE"):
            return Node("bool", ln, col, v=1 if v == "TRUE" else 0)
        if k == "op" and v == "(":
            e = self.parse_expr(ts)
            ts.expect_op(")")
            return Node("paren", ln, col, a=e)
        if k == "op" and v in "+-":
            ts.i -= 1
            return self.p_add(ts)
        if k == "id":
            if ts.is_op("("):
                ts.next()
                args = []
                if not ts.is_op(")"):
                    args = self.parse_args(ts)
                ts.expect_op(")")
                return Node("ref", ln, col, name=v, args=args)
            return Node("var", ln, col, name=v)
        err(f"unexpected {TS.describe(tk)} in expression", tk)


STMT_KW = {"IF", "DO", "DOWHILE", "SELECTCASE", "CALL", "GOTO", "CONTINUE", "EXIT", "CYCLE", "RETURN", "STOP",
           "PRINT", "ASM"}


# =====================================================================
# Types, symbols, storage, declaration analysis
# =====================================================================
SIZE = {"I1": 1, "U1": 1, "I2": 2, "L": 1}
SIGNED = {"I1": True, "U1": False, "I2": True, "L": False}
RANGE = {"I1": (-128, 127), "U1": (0, 255), "I2": (-32768, 32767), "L": (0, 1)}
TYNAME = {"I1": "INTEGER*1", "U1": "BYTE", "I2": "INTEGER*2", "L": "LOGICAL", "C": "constant"}
FAST_LO, FAST_HI = 0x20, 0xE7       # allocatable fast page bytes (0xE8-0xEF runtime scratch, 0xF0-0xFF stdlib)
RAM_BASE, RAM_LIMIT = 0x8100, 0xFE00
INTRINSIC_FUNCS = {"IAND", "IOR", "IEOR", "NOT", "ISHFT", "ISHFTC", "BTEST", "IBSET", "IBCLR", "ABS", "MIN", "MAX",
                   "INT1", "INT2", "UINT1", "LOC", "PEEK", "INP", "MOD", "RAND", "MUL8"}
INTRINSIC_SUBS = {"POKE", "OUTP", "GOTOXY", "PUTC", "PUTS", "PUTHEX", "VWAIT"}


class Storage:
    def __init__(self, name, size, fast_req=False, fixed=None):
        self.name, self.size, self.fast_req, self.fixed = name, size, fast_req, fixed
        self.use = 0
        self.fast = False
        self.addr = 0x8100          # provisional (pass 1); real after placement
        self.init = {}              # byte offset -> value (DATA)
        self.placed = False


class Sym:
    def __init__(self, name, ty, kind="var"):
        self.name, self.ty, self.kind = name, ty, kind     # kind: var const port
        self.dims = None
        self.const = None
        self.storage = None
        self.off = 0
        self.dummy = False
        self.slot = None
        self.ptr = None            # Cray pointer symbol (this is the pointee)
        self.port = None
        self.at = None
        self.fast = False
        self.is_result = False
        self.pointer_var = False
        self.line = 0

    def nelem(self):
        n = 1
        for lo, hi in self.dims or []:
            n *= (hi - lo + 1)
        return n

    def bytes(self):
        return self.nelem() * SIZE[self.ty]


class Prog:
    """Everything shared between the codegen passes."""

    def __init__(self):
        self.units = {}
        self.modules = {}
        self.commons = {}          # block -> (Storage, [(off, size, ty)])
        self.storages = []
        self.tmps = {}
        self.fixed = []
        self.argsites = {}         # (callee, arg index) -> {key: (slot storage, address fn)} or 'dyn' flag
        self.hoist = {}            # (callee, arg index) -> (slot storage, address fn): constant slot, set at start-up

    def storage(self, name, size, fast_req=False, fixed=None):
        s = Storage(name, size, fast_req, fixed)
        self.storages.append(s)
        return s

    def tmp(self, name, size):
        if name not in self.tmps:
            self.tmps[name] = self.storage(name, size)
        return self.tmps[name]


class UnitInfo:
    def __init__(self, node):
        self.node = node
        self.kind, self.name, self.args = node.kind, node.name, node.args
        self.rtype = node.rtype
        self.syms = {}
        self.result = None
        self.calls = []            # (callee name, node)
        self.label = "U_" + node.name
        self.defined_labels = set()


def cval(e, syms=None):
    """Compile-time integer value of an expression or None."""
    k = e.k
    if k == "num":
        return e.v
    if k == "bool":
        return e.v
    if k == "str":
        return ord(e.v) if len(e.v) == 1 else None
    if k == "paren":
        return cval(e.a, syms)
    if k == "var":
        s = (syms or {}).get(e.name)
        if s is not None and s.kind == "const":
            return s.const
        return None
    if k == "conv":
        v = cval(e.a, syms)
        return None if v is None else wrap(v, e.ty)
    if k == "un":
        v = cval(e.a, syms)
        if v is None:
            return None
        if e.op == "NEG":
            return -v
        if e.op == "NOT":
            return 1 - v if v in (0, 1) else None
        return None
    if k == "bin":
        a, b = cval(e.a, syms), cval(e.b, syms)
        if a is None or b is None:
            return None
        o = e.op
        if o == "+":
            return a + b
        if o == "-":
            return a - b
        if o == "*":
            return a * b
        if o in ("/", "MOD"):
            if b == 0:
                err("division by zero in constant expression", e)
            q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
            return q if o == "/" else a - q * b
        return None
    if k == "ref" and e.name in ("IAND", "IOR", "IEOR", "ISHFT") and syms is not None and e.name not in syms:
        v = [cval(x, syms) for x in e.args]
        if None in v or len(v) != 2:
            return None
        if e.name == "IAND":
            return v[0] & v[1]
        if e.name == "IOR":
            return v[0] | v[1]
        if e.name == "IEOR":
            return v[0] ^ v[1]
        return (v[0] << v[1]) & 0xFFFF if v[1] >= 0 else (v[0] & 0xFFFF) >> -v[1]
    return None


def wrap(v, ty):
    sz = SIZE[ty] * 8
    v &= (1 << sz) - 1
    if SIGNED[ty] and v >= 1 << (sz - 1):
        v -= 1 << sz
    return v


def const_int(e, syms, what="constant"):
    v = cval(e, syms)
    if v is None:
        err(f"{what} must be a constant expression", e)
    return v


def analyze_unit(prog, node):
    ui = UnitInfo(node)
    syms = ui.syms
    name_u = node.name
    if not any(d.what == "IMPLICIT" for d in node.decls):
        err(f"IMPLICIT NONE is required in {node.kind} {node.name}", node)

    def new_sym(nm_tok, ty):
        nm = nm_tok[1]
        if nm in syms:
            err(f"'{nm}' is already declared", nm_tok)
        s = Sym(nm, ty)
        s.line = nm_tok[2]
        syms[nm] = s
        return s

    def dims_of(dl, is_dummy, tok):
        out = []
        for i, (lo, hi) in enumerate(dl):
            if hi is None and lo is None:
                if not is_dummy or i != len(dl) - 1:
                    err("assumed-size bound (*) is only allowed on the last dimension of a dummy argument", tok)
                out.append((1, None))
                continue
            l = 1 if lo is None else const_int(lo, syms, "array bound")
            if hi is None:
                if not is_dummy or i != len(dl) - 1:
                    err("assumed-size bound (*) is only allowed on the last dimension of a dummy argument", tok)
                out.append((l, None))
                continue
            h = const_int(hi, syms, "array bound")
            if h < l:
                err(f"array upper bound {h} is below lower bound {l}", tok)
            out.append((l, h))
        return out

    # function result symbol
    if node.kind == "function":
        if node.rtype:
            r = Sym(name_u, node.rtype)
            r.is_result = True
            syms[name_u] = r
    for d in node.decls:
        if d.what in TYPE_KW:
            for (nm, dims, init, tok) in d.ents:
                a = d.attrs
                if nm == name_u and node.kind == "function":
                    if node.rtype:
                        err(f"result type of function {nm} declared twice", tok)
                    s = Sym(nm, d.ty)
                    s.is_result = True
                    syms[nm] = s
                    node.rtype = d.ty
                    ui.rtype = d.ty
                    continue
                s = new_sym(tok, d.ty)
                dl = dims if dims is not None else a.get("DIMENSION")
                is_dummy = nm in node.args
                if dl is not None:
                    s.dims = dims_of(dl, is_dummy, tok)
                if "PARAMETER" in a:
                    if init is None:
                        err(f"PARAMETER {nm} needs a value", tok)
                    if s.dims:
                        err("array PARAMETER is not supported", tok)
                    v = const_int(init, syms, "PARAMETER value")
                    lo, hi = RANGE[s.ty]
                    if not lo <= v <= hi:
                        err(f"PARAMETER value {v} does not fit {TYNAME[s.ty]}", tok)
                    s.kind, s.const = "const", v
                    continue
                if "FAST" in a:
                    s.fast = True
                if "AT" in a:
                    s.at = const_int(a["AT"], syms, "AT address")
                if "PORT" in a:
                    k = const_int(a["PORT"], syms, "PORT number")
                    if not 0 <= k <= 0x1F:
                        err("PORT number must be 0..0x1F", tok)
                    if SIZE[s.ty] != 1 or s.dims:
                        err("a PORT variable must be an 8-bit scalar", tok)
                    s.kind, s.port = "port", k
                if init is not None:
                    s.init_expr = init
                if s.kind == "port" and (s.fast or s.at is not None):
                    err("PORT cannot be combined with FAST or AT", tok)
                if s.fast and s.at is not None:
                    err("FAST and AT cannot be combined", tok)
    # sweep 1b: PARAMETER statements, DIMENSION, USE
    for d in node.decls:
        if d.what == "USE":
            m = prog.modules.get(d.module)
            if m is None:
                err(f"unknown module {d.module} (modules must come first in the file)", d)
            for nm, s in m.items():
                if nm in syms:
                    err(f"'{nm}' from module {d.module} conflicts with a local declaration", d)
                syms[nm] = s
        elif d.what == "PARAMETER":
            for nm, e, tok in d.items:
                s = syms.get(nm)
                if s is None:
                    err(f"'{nm}' is not declared (IMPLICIT NONE); declare its type before PARAMETER", tok)
                v = const_int(e, syms, "PARAMETER value")
                lo, hi = RANGE[s.ty]
                if not lo <= v <= hi:
                    err(f"PARAMETER value {v} does not fit {TYNAME[s.ty]}", tok)
                s.kind, s.const = "const", v
        elif d.what == "DIMENSION":
            for nm, dl, tok in d.names:
                s = syms.get(nm)
                if s is None:
                    err(f"'{nm}' is not declared (declare its type before DIMENSION)", tok)
                s.dims = dims_of(dl, nm in node.args, tok)
    # dummy arguments
    for a in node.args:
        s = syms.get(a)
        if s is None:
            err(f"dummy argument '{a}' has no declared type (IMPLICIT NONE)", node)
        if s.kind != "var":
            err(f"dummy argument '{a}' cannot be a PARAMETER or PORT", node)
        s.dummy = True
        s.slot = prog.storage(f"{name_u}.{a}.slot", 2)
    if node.kind == "function":
        r = syms.get(name_u)
        if r is None:
            err(f"function {name_u} has no declared result type", node)
        ui.result = r
        r.storage = prog.storage(f"{name_u}.result", SIZE[r.ty])
    # allocate static storage
    for nm, s in list(syms.items()):
        if s.kind != "var" or s.dummy or s.storage is not None or getattr(s, "_owner", None) not in (None, name_u):
            continue
        if s.is_result:
            continue
        s._owner = name_u
        nb = s.bytes()
        if nb > 0x7000:
            err(f"array {nm} is too large", node)
        s.storage = prog.storage(f"{name_u}.{nm}", nb, fast_req=s.fast, fixed=s.at)
    # sweep 2: POINTER, COMMON, DATA
    for d in node.decls:
        if d.what == "POINTER":
            for pn, bn, tok in d.items:
                p, b = syms.get(pn), syms.get(bn)
                if p is None:
                    err(f"pointer variable '{pn}' is not declared", tok)
                if b is None:
                    err(f"pointee '{bn}' is not declared", tok)
                if p.ty != "I2" or p.dims or p.kind != "var":
                    err(f"Cray pointer variable '{pn}' must be a scalar INTEGER*2", tok)
                if b.dummy or b.kind != "var" or b.storage is None and not b.dummy:
                    err(f"pointee '{bn}' must be an ordinary variable or array", tok)
                if b.at is not None or b.fast:
                    err("a pointee cannot have FAST or AT", tok)
                b.ptr = p
                p.pointer_var = True
                # pointee needs no storage of its own
                try:
                    prog.storages.remove(b.storage)
                except ValueError:
                    pass
                b.storage = None
        elif d.what == "COMMON":
            offs, off = [], 0
            blk = d.block
            for nm, dl, tok in d.names:
                s = syms.get(nm)
                if s is None:
                    err(f"'{nm}' is not declared (declare its type before COMMON)", tok)
                if s.dummy or s.kind != "var":
                    err(f"'{nm}' cannot be in COMMON", tok)
                if dl is not None:
                    s.dims = dims_of(dl, False, tok)
                offs.append((s, off, tok))
                off += s.bytes()
            if blk not in prog.commons:
                st = prog.storage("common." + blk, off)
                prog.commons[blk] = (st, [(o, s.bytes(), s.ty) for s, o, _ in offs])
            st, lay = prog.commons[blk]
            if st.size != off or lay != [(o, s.bytes(), s.ty) for s, o, _ in offs]:
                err(f"COMMON /{blk}/ layout differs from its first declaration", d)
            for s, o, tok in offs:
                if s.storage is not None and s.storage is not st:
                    try:
                        prog.storages.remove(s.storage)
                    except ValueError:
                        pass
                s.storage, s.off = st, o
    for d in node.decls:
        if d.what == "DATA":
            for nm, idx, vals, tok in d.items:
                s = syms.get(nm)
                if s is None:
                    err(f"'{nm}' is not declared", tok)
                add_data(s, idx, vals, syms, tok)
    for nm, s in syms.items():
        ie = getattr(s, "init_expr", None)
        if ie is not None and s.kind == "var" and not s.dummy and getattr(s, "_owner", name_u) == name_u:
            add_data(s, None, [(1, ie)], syms, ie)
            s.init_expr = None
    ui.node = node
    return ui


def add_data(s, idx, vals, syms, tok):
    if s.kind != "var" or s.dummy or s.storage is None:
        err(f"'{s.name}' cannot be initialised with DATA", tok)
    flat = []
    for rep, e in vals:
        n = 1 if isinstance(rep, int) else const_int(rep, syms, "DATA repeat count")
        if e.k == "str" and len(e.v) != 1:
            for ch in e.v * n:
                flat.append(ord(ch))
            continue
        v = cval(e, syms)
        if v is None:
            err("DATA values must be constants", e)
        flat += [v] * n
    es = SIZE[s.ty]
    if idx is not None:
        if not s.dims:
            err(f"'{s.name}' is not an array", tok)
        iv = [const_int(x, syms, "DATA subscript") for x in idx]
        start = elem_index(s, iv, tok)
    else:
        start = 0
    cap = s.nelem() - start if idx is None or True else 1
    if len(flat) > cap:
        err(f"too many DATA values for '{s.name}' ({len(flat)} > {cap})", tok)
    if idx is None and s.dims and len(flat) != s.nelem() and len(flat) != 1 and False:
        pass
    for i, v in enumerate(flat):
        lo, hi = RANGE[s.ty]
        if s.ty in ("I1", "U1"):
            lo, hi = -128, 255
        if s.ty == "I2":
            lo, hi = -32768, 65535
        if not lo <= v <= hi:
            err(f"DATA value {v} does not fit {TYNAME[s.ty]}", tok)
        v &= (1 << (8 * es)) - 1
        for b in range(es):
            s.storage.init[s.off + (start + i) * es + b] = (v >> (8 * b)) & 0xFF


def elem_index(s, iv, tok):
    """0-based column-major element index of constant subscripts."""
    if len(iv) != len(s.dims):
        err(f"'{s.name}' needs {len(s.dims)} subscript(s)", tok)
    idx, mult = 0, 1
    for (lo, hi), v in zip(s.dims, iv):
        if v < lo or (hi is not None and v > hi):
            err(f"subscript {v} of '{s.name}' is outside {lo}:{hi}", tok)
        idx += (v - lo) * mult
        if hi is not None:
            mult *= hi - lo + 1
    return idx


# =====================================================================
# Code generator
# =====================================================================
ARITH = {"+", "-", "*", "/", "MOD"}
CMPOPS = {"EQ", "NE", "LT", "LE", "GT", "GE"}
LOGOPS = {"AND", "OR", "EQV", "NEQV"}
Z_READERS = {"BEQ", "BNE", "BMI", "BPL", "BEQF", "BNEF", "BMIF", "BPLF", "PUSHF"}


def io_fast_ram(operand):
    """True when an "[IO:k]" operand is a fast-RAM byte (k >= 0x20). Ports are k < 0x20 (DL-012);
    an operand whose k is not a plain number counts as a port."""
    m = re.fullmatch(r"\[IO:(0x[0-9A-Fa-f]+|\d+)\]", operand)
    return bool(m) and int(m.group(1), 0) >= 0x20


def hx(v):
    return f"0x{v:02X}"


def adapt(ty, v):
    if ty == "I2":
        return "I2"
    lo, hi = RANGE[ty]
    return ty if lo <= v <= hi else "I2"


def walk(node):
    """Yield every Node below (and including) node."""
    if isinstance(node, Node):
        yield node
        for v in node.__dict__.values():
            if isinstance(v, (Node, list, tuple)):
                yield from walk(v)
    elif isinstance(node, (list, tuple)):
        for x in node:
            yield from walk(x)


class Gen:
    def __init__(self, prog, infos, counting, stdlib_dir):
        self.prog, self.infos, self.counting = prog, infos, counting
        self.out = []
        self.nlab = 0
        self.weight = 1
        self.rt = set()
        self.stdlib = False
        self.rodata = []            # (label, [bytes]) or (label, string)
        self.strs = {}
        self.tmpn = 0
        self.unit = None
        self.syms = {}
        self.loops = []
        self.used_labels = {}
        self.stdlib_dir = stdlib_dir
        self.edges = []             # call graph edges (caller, callee, node)
        self.ywalk = None           # pointee symbol currently walked through Y with [Y+]
        self.ywalks = 0

    # ---- emission helpers
    def i(self, text):
        self.out.append("        " + text)

    def lab(self, name):
        self.out.append(name + ":")

    def newlab(self, hint="L"):
        self.nlab += 1
        return f"{hint}{self.nlab}"

    def br(self, op, label):
        self.i(f"{op} {label}")

    def callf(self, name):
        self.rt.add(name)
        self.i(f"CALLF {name}")

    def callp(self, name):
        self.stdlib = True
        self.i(f"CALLP {name}")

    def touch(self, st, w=1):
        if self.counting:
            st.use += self.weight * w

    # ---- symbols
    def lookup(self, node, name=None):
        nm = name or node.name
        s = self.syms.get(nm)
        if s is None:
            err(f"'{nm}' is not declared (IMPLICIT NONE)", node)
        return s

    def new_tmp(self, ty, size=None):
        self.tmpn += 1
        st = self.prog.tmp(f"tmp{self.tmpn}", size or SIZE[ty])
        s = Sym(f"tmp{self.tmpn}", ty)
        s.storage = st
        return s

    def varnode(self, sym, like=None):
        n = Node("var", getattr(like, "line", 0), getattr(like, "col", 0), name=sym.name)
        n.sym = sym
        return n

    def getsym(self, e):
        s = getattr(e, "sym", None)
        return s if s is not None else self.lookup(e)

    # ---- types
    def typeof(self, e):
        k = e.k
        if k == "num":
            return "C"
        if k == "str":
            if len(e.v) != 1:
                err("a string literal can only be used in PRINT, DATA, ASM or CALL PUTS", e)
            return "C"
        if k == "bool":
            return "L"
        if k == "paren":
            return self.typeof(e.a)
        if k == "conv":
            return e.ty
        if k == "var":
            s = self.getsym(e)
            if s.dims:
                err(f"array '{s.name}' used without subscripts", e)
            if s.kind == "const":
                return "L" if s.ty == "L" else "C"
            return s.ty
        if k == "un":
            ta = self.typeof(e.a)
            if e.op == "NOT":
                if ta != "L":
                    err(".NOT. needs a LOGICAL operand (use NOT() for bitwise complement)", e)
                return "L"
            if ta == "L":
                err("unary minus on a LOGICAL", e)
            return ta
        if k == "bin":
            op = e.op
            ta, tb = self.typeof(e.a), self.typeof(e.b)
            if op in LOGOPS:
                if ta != "L" or tb != "L":
                    err(f".{op}. needs LOGICAL operands (use IAND/IOR/IEOR for bits)", e)
                return "L"
            if "L" in (ta, tb):
                err("LOGICAL operand in an arithmetic or relational expression", e)
            if op in CMPOPS:
                return "L"
            t = self.common(ta, tb, e.a, e.b)
            if t == "C" and cval(e, self.syms) is None:
                err("constant expression could not be evaluated", e)
            return t
        if k == "ref":
            return self.typeof_ref(e)
        err(f"internal: typeof {k}", e)

    def common(self, ta, tb, a, b):
        if ta == "C" and tb == "C":
            return "C"
        if ta == "C":
            return adapt(tb, cval(a, self.syms))
        if tb == "C":
            return adapt(ta, cval(b, self.syms))
        if ta == tb:
            return ta
        return "I2"

    def typeof_ref(self, e):
        nm = e.name
        s = self.syms.get(nm)
        if s is not None:
            if not s.dims:
                if s.is_result and nm == self.unit.name:
                    err(f"recursive reference to function {nm} is not supported", e)
                err(f"'{nm}' is not an array or function", e)
            return s.ty
        if nm in INTRINSIC_FUNCS:
            a = e.args
            n = len(a)
            want = {"IAND": 2, "IOR": 2, "IEOR": 2, "NOT": 1, "ISHFT": 2, "BTEST": 2, "IBSET": 2, "IBCLR": 2, "ABS": 1,
                    "INT1": 1, "INT2": 1, "UINT1": 1, "LOC": 1, "PEEK": 1, "INP": 1, "MOD": 2, "RAND": 0, "MUL8": 2}
            if nm in want and n != want[nm]:
                err(f"{nm} takes {want[nm]} argument(s)", e)
            if nm in ("MIN", "MAX") and n < 2:
                err(f"{nm} needs at least 2 arguments", e)
            if nm == "ISHFTC" and n not in (2, 3):
                err("ISHFTC takes 2 or 3 arguments", e)
            if nm in ("IAND", "IOR", "IEOR", "MOD"):
                for x in a:
                    self.no_logical(self.typeof(x), e)
                t = self.common(self.typeof(a[0]), self.typeof(a[1]), a[0], a[1])
                return "I2" if t == "C" else t
            if nm in ("NOT", "ISHFT", "ISHFTC", "IBSET", "IBCLR", "ABS"):
                t = self.typeof(a[0])
                self.no_logical(t, e)
                return "I2" if t == "C" else t
            if nm in ("MIN", "MAX"):
                ts = [self.typeof(x) for x in a]
                for t0 in ts:
                    self.no_logical(t0, e)
                nc = {t0 for t0 in ts if t0 != "C"}
                if len(nc) != 1:
                    return "I2"
                T = nc.pop()
                for x, t0 in zip(a, ts):
                    if t0 == "C" and adapt(T, cval(x, self.syms)) != T:
                        return "I2"
                return T
            return {"BTEST": "L", "INT1": "I1", "UINT1": "U1", "INT2": "I2", "LOC": "I2", "PEEK": "U1", "INP": "U1",
                    "RAND": "U1", "MUL8": "I2"}[nm]
        ui = self.infos.get(nm)
        if ui is None or ui.kind != "function":
            err(f"'{nm}' is not a declared array, intrinsic or function", e)
        return ui.rtype

    def no_logical(self, t, e):
        if t == "L":
            err("LOGICAL argument where an integer is required", e)

    # ---- low-level value handling (value in A, hi byte in R3)
    def loc_of(self, st, off=0):
        a = st.addr + off
        if st.fast or 0xFF20 <= a <= 0xFFFF:
            return ("fast", a - 0xFF00)
        return ("abs", a)

    def setx(self, a):
        self.i(f"LDI XH,#{hx(a >> 8)}")
        self.i(f"LDI XL,#{hx(a & 0xFF)}")

    def load_loc(self, loc, size):
        kind, v = loc
        if kind == "y":
            self.i("LD [Y+]")
            return
        if kind in ("fast", "port"):
            if size == 1:
                self.i(f"LD [IO:{hx(v)}]")
            else:
                self.i(f"LD R3,[IO:{hx(v + 1)}]")          # DL-011: LD r,[IO:k], flags untouched
                self.i(f"LD [IO:{hx(v)}]")
            return
        if kind == "abs":
            self.setx(v)
        if size == 1:
            self.i("LD [X]")
        else:
            self.i("LD [X+]")
            self.i("TAR R0")
            self.i("LD [X]")
            self.i("TAR R3")
            self.i("TRA R0")

    def store_loc(self, loc, size):
        kind, v = loc
        if kind == "y":
            self.i("ST [Y+]")
            return
        if kind in ("fast", "port"):
            self.i(f"ST [IO:{hx(v)}]")
            if size == 2:
                self.i("TRA R3")
                self.i(f"ST [IO:{hx(v + 1)}]")
            return
        if kind == "abs":
            self.setx(v)
        if size == 1:
            self.i("ST [X]")
        else:
            self.i("ST [X+]")
            self.i("ST R3,[X]")                        # DL-011: ST r,[p]

    def conv(self, src, dst):
        """Convert the value in A (R3) from type src to type dst."""
        if dst == src or dst == "C":
            return
        ss, ds = SIZE[src], SIZE[dst]
        if ds == 1 or ss == 2:
            return                       # truncate / same width
        if SIGNED[src]:
            L = self.newlab()
            self.i("LDI R3,#0")
            self.i("TST A,#0x80")
            self.br("BEQ", L)
            self.i("LDI R3,#0xFF")
            self.lab(L)
        else:
            self.i("LDI R3,#0")

    def push_val(self, sz):
        self.i("PUSH A")
        if sz == 2:
            self.i("PUSH R3")

    def pop_val(self, sz):
        if sz == 2:
            self.i("POP R3")
        self.i("POP A")

    def to_r12(self, sz):
        self.i("TAR R1")
        if sz == 2:
            self.i("MOV R2,R3")

    def const_load(self, v, ty):
        lo, hi = RANGE[ty]
        if ty in ("I1", "U1"):
            lo, hi = -128, 255
        if ty == "I2":
            lo, hi = -32768, 65535
        if not lo <= v <= hi:
            err(f"constant {v} does not fit {TYNAME[ty]}", getattr(self, "curnode", None))
        v &= (1 << (8 * SIZE[ty])) - 1
        self.i(f"LDI A,#{hx(v & 0xFF)}")
        if SIZE[ty] == 2:
            self.i(f"LDI R3,#{hx(v >> 8)}")

    def simple(self, e):
        k = e.k
        if k in ("num", "bool", "str"):
            return True
        if k == "paren":
            return self.simple(e.a)
        if k == "conv":
            return self.simple(e.a)
        if k == "var":
            s = self.getsym(e)
            return s.kind in ("const", "port") or (not s.dummy and s.ptr is None and not s.dims)
        return False

    # ---- expression generation
    def gen(self, e, want=None):
        """Emit code leaving the value of e in A (R3 for 16-bit). Returns its type (= want if given)."""
        t = self.typeof(e)
        c = cval(e, self.syms)
        if c is not None and (t == "C" or t == "L"):
            if t == "L":
                if want not in (None, "L"):
                    err("cannot convert LOGICAL to integer here", e)
                self.const_load(c, "L")
                return "L"
            ty = want or ("I1" if -128 <= c <= 127 else "U1" if 0 <= c <= 255 else "I2")
            if ty == "L":
                err("an integer expression where a LOGICAL is required", e)
            self.curnode = e
            self.const_load(c, ty)
            return ty
        r = self.gen_nc(e, t)
        if want is not None and want != r:
            if r == "L" and want != "L":
                err("cannot convert LOGICAL to integer here", e)
            if want == "L" and r != "L":
                err("an integer expression where a LOGICAL is required", e)
            self.conv(r, want)
            return want
        return r

    def gen_nc(self, e, t):
        k = e.k
        if k == "paren":
            return self.gen(e.a)
        if k == "conv":
            r = self.gen(e.a)
            if r == "L":
                err("cannot convert a LOGICAL", e)
            self.conv(r, e.ty)
            return e.ty
        if k == "var":
            return self.gen_var(e)
        if k == "un":
            return self.gen_un(e, t)
        if k == "bin":
            return self.gen_bin(e, t)
        if k == "ref":
            return self.gen_ref(e, t)
        err(f"internal: gen {k}", e)

    # ---- variables / array elements
    def gen_var(self, e):
        s = self.getsym(e)
        if s.kind == "port":
            self.touch_none()
            self.load_loc(("port", s.port), 1)
            return s.ty
        if s.dims:
            err(f"array '{s.name}' used without subscripts", e)
        self.load_sym(s, [], e)
        return s.ty

    def touch_none(self):
        pass

    def load_sym(self, s, idx, node):
        loc = self.elem_loc(s, idx, node)
        self.load_loc(loc, SIZE[s.ty])

    def elem_loc(self, s, idx, node):
        """Location of the variable/element; emits address code into X when it is dynamic."""
        if s.kind == "port":
            return ("port", s.port)
        if self.ywalk is not None and s is self.ywalk and not idx:
            return ("y", 0)
        if s.dims is None and idx:
            err(f"'{s.name}' is not an array", node)
        if s.dims is not None and len(idx) != len(s.dims):
            err(f"'{s.name}' needs {len(s.dims)} subscript(s), got {len(idx)}", node)
        static = (not s.dummy) and s.ptr is None
        cvs = [cval(x, self.syms) for x in idx]
        if static and None not in cvs:
            off = elem_index(s, cvs, node) * SIZE[s.ty] if idx else 0
            self.touch(s.storage)
            return self.loc_of(s.storage, s.off + off)
        if static and s.dims and len(idx) == 1 and SIZE[s.ty] == 1 and self.typeof(idx[0]) == "U1":
            # fast path: unsigned byte index
            base = (s.storage.addr + s.off - s.dims[0][0]) & 0xFFFF
            self.touch(s.storage)
            self.gen(idx[0], "U1")
            self.i(f"ADD A,#{hx(base & 0xFF)}")
            self.i("TAR XL")
            self.i(f"LDI A,#{hx(base >> 8)}")
            self.i("ADC A,#0")
            self.i("TAR XH")
            return ("x", 0)
        if static and s.dims and len(idx) == 1 and len(s.dims) == 1 and SIZE[s.ty] == 1:
            fi = self.i2_fast_index(idx[0])
            if fi is not None:
                # 16-bit fast-page index (+ constant): the constant folds into the base address;
                # the carry survives LD/TAR, so no register traffic is needed
                k, add = fi
                base = (s.storage.addr + s.off - s.dims[0][0] + add) & 0xFFFF
                self.touch(s.storage)
                self.i(f"LD [IO:{hx(k)}]")
                self.i(f"ADD A,#{hx(base & 0xFF)}")
                self.i("TAR XL")
                self.i(f"LD [IO:{hx(k + 1)}]")
                self.i(f"ADC A,#{hx(base >> 8)}")
                self.i("TAR XH")
                return ("x", 0)
        if (s.dummy or s.ptr is not None) and not idx and s.dims is None:
            ps = self.ptr_sym(s)
            self.touch(ps.storage)
            loc = self.loc_of(ps.storage)
            if loc[0] == "fast":
                self.i(f"LD XL,[IO:{hx(loc[1])}]")         # DL-011: LD r,[IO:k]
                self.i(f"LD XH,[IO:{hx(loc[1] + 1)}]")
                return ("x", 0)
        self.gen_addr(s, idx, node)
        self.i("TAR XL")
        self.i("MOV XH,R3")
        return ("x", 0)

    # ---- DL-011 helpers: operands that need no register traffic
    def strip_paren(self, e):
        while e.k == "paren":
            e = e.a
        return e

    def fast_scalar(self, e):
        """Fast-page address k of a plain static scalar variable node, else None (never in the counting pass)."""
        e = self.strip_paren(e)
        if e.k != "var":
            return None
        s = self.getsym(e)
        if s.kind != "var" or s.dims or s.dummy or s.ptr is not None or s.storage is None:
            return None
        if self.ywalk is not None and s is self.ywalk:
            return None
        loc = self.loc_of(s.storage, s.off)
        return loc[1] if loc[0] == "fast" else None

    def x_safe(self, e):
        """Evaluating e touches only A (and R3) and no port: constants and fast-page scalars."""
        e = self.strip_paren(e)
        if cval(e, self.syms) is not None:
            return True
        if e.k == "conv":
            return self.x_safe(e.a)
        return self.fast_scalar(e) is not None

    def i2_fast_index(self, e):
        """(k, add) when e is an INTEGER*2 fast-page scalar [+/- constant]: value = [k+1:k] + add (mod 65536)."""
        e = self.strip_paren(e)
        if self.typeof(e) != "I2":
            return None
        if e.k == "conv" and e.ty == "I2":
            return self.i2_fast_index(e.a)
        k = self.fast_scalar(e)
        if k is not None:
            return (k, 0) if self.typeof(e) == "I2" else None
        if e.k == "bin" and e.op in ("+", "-"):
            ca, cb = cval(e.a, self.syms), cval(e.b, self.syms)
            if cb is not None and ca is None:
                r = self.i2_fast_index(e.a)
                if r is not None:
                    return (r[0], r[1] + (cb if e.op == "+" else -cb))
            if ca is not None and cb is None and e.op == "+":
                r = self.i2_fast_index(e.b)
                if r is not None:
                    return (r[0], r[1] + ca)
        return None

    def fast_operand(self, e, OT):
        """(lo address, is_port) when e is a scalar whose bytes can be loaded straight into registers
        with LD r,[IO:k] (fast-page variable or PORT variable of exactly type OT), else None."""
        e = self.strip_paren(e)
        while e.k == "conv" and self.typeof(e.a) == e.ty and e.ty != "L":
            e = self.strip_paren(e.a)
        if e.k != "var":
            return None
        s = self.getsym(e)
        if s.kind == "port" and SIZE[OT] == 1 and self.typeof(e) == OT:
            return (s.port, True)
        if self.typeof(e) != OT:
            return None
        k = self.fast_scalar(e)
        return (k, False) if k is not None else None

    def mem_operand_ok(self, e, OT):
        """True when the 8-bit operand e can be addressed through X by pure address code that uses no
        register but A, XL, XH (so it can feed ALU A,[X])."""
        e = self.strip_paren(e)
        if e.k not in ("var", "ref") or SIZE[OT] != 1:
            return False
        if e.k == "ref":
            s = self.syms.get(e.name)
            idx = e.args
            if s is None or not s.dims:
                return False
        else:
            s = self.getsym(e)
            idx = []
            if s.dims:
                return False
        t = self.typeof(e)
        if SIZE[t] != 1 or (t == "L") != (OT == "L"):
            return False
        return self.addr_rfree(s, idx, e)

    def addr_rfree(self, s, idx, e):
        """True when elem_loc(s, idx) is pure address code using only A, XL, XH (no R0-R3, no stack) and
        ends in X (or in an absolute RAM address that setx can load)."""
        if s.kind != "var" or (self.ywalk is not None and s is self.ywalk) or s.storage is None and not s.dummy:
            return False
        if s.dims is None and idx or s.dims is not None and len(idx) != len(s.dims):
            return False
        static = not s.dummy and s.ptr is None
        cvs = [cval(x, self.syms) for x in idx]
        if static and None not in cvs:
            off = elem_index(s, cvs, e) * SIZE[s.ty] if idx else 0
            return self.loc_of(s.storage, s.off + off)[0] == "abs"
        if static and s.dims and len(idx) == 1 and len(s.dims) == 1 and SIZE[s.ty] == 1:
            if self.typeof(idx[0]) == "U1" and self.x_safe(idx[0]):
                return True
            return self.i2_fast_index(idx[0]) is not None
        if (s.dummy or s.ptr is not None) and not idx and s.dims is None:
            return self.loc_of(self.ptr_sym(s).storage)[0] == "fast"
        return False

    def emit_mem_addr(self, e):
        e = self.strip_paren(e)
        if e.k == "ref":
            s, idx = self.syms[e.name], e.args
        else:
            s, idx = self.getsym(e), []
        loc = self.elem_loc(s, idx, e)
        if loc[0] == "abs":
            if not (not s.dummy and s.ptr is None):
                raise AssertionError("mem operand")
            self.touch(s.storage)
            self.setx(loc[1])
        elif loc[0] != "x":
            raise AssertionError("mem operand kind " + loc[0])

    def ptr_sym(self, s):
        """Hidden INTEGER*2 symbol holding the runtime base address of a dummy or pointee."""
        if s.ptr is not None:
            return s.ptr
        h = getattr(s, "_slotsym", None)
        if h is None:
            h = Sym(s.name + ".slot", "I2")
            h.storage = s.slot
            s._slotsym = h
        return h

    def gen_addr(self, s, idx, node):
        """Emit code computing the element address (16-bit) into A/R3 as INTEGER*2."""
        es = SIZE[s.ty]
        mk = lambda op, a, b: Node("bin", node.line, node.col, op=op, a=a, b=b)
        num = lambda v: Node("num", node.line, node.col, v=v)
        conv2 = lambda x: Node("conv", node.line, node.col, ty="I2", a=x)
        var_total, const_off = None, 0
        if idx:
            mult = 1
            for (lo, hi), x in zip(s.dims, idx):
                cx = cval(x, self.syms)
                if cx is not None:
                    const_off += (cx - lo) * mult
                else:
                    term = conv2(x)
                    if mult != 1:
                        term = mk("*", term, num(mult))
                    var_total = term if var_total is None else mk("+", var_total, term)
                    const_off -= lo * mult
                if hi is not None:
                    mult *= hi - lo + 1
            if es != 1:
                if var_total is not None:
                    var_total = mk("*", var_total, num(es))
                const_off *= es
        base = None
        if s.dummy or s.ptr is not None:
            base = self.varnode(self.ptr_sym(s), node)
            self.touch(self.ptr_sym(s).storage)
        else:
            self.touch(s.storage)
            const_off += s.storage.addr + s.off
        full = None
        for part in (base, var_total):
            if part is not None:
                full = part if full is None else mk("+", conv2(full) if full.k == "var" else full, part)
        c = const_off & 0xFFFF
        if full is None:
            self.const_load(c, "I2")
            return "I2"
        if c:
            full = mk("+", conv2(full) if full.k == "var" else full, num(c))
        return self.gen(full, "I2")

    def gen_ref(self, e, t):
        nm = e.name
        s = self.syms.get(nm)
        if s is not None:
            if not s.dims:
                self.typeof_ref(e)
            loc = self.elem_loc(s, e.args, e)
            self.load_loc(loc, SIZE[s.ty])
            return s.ty
        if nm in INTRINSIC_FUNCS:
            return self.gen_intrinsic(e, t)
        return self.gen_call(e, nm, e.args, True)

    # ---- unary / binary
    def gen_un(self, e, t):
        if e.op == "NOT":
            return self.gen_logic_value(e)
        T = t
        self.gen(e.a, T)
        if SIZE[T] == 1:
            self.i("XOR A,#0xFF")
            self.i("ADD A,#1")
        else:
            self.i("TAR R1")
            self.i("LDI A,#0")
            self.i("SUB A,R1")
            self.i("TAR R1")
            self.i("LDI A,#0")
            self.i("SBC A,R3")
            self.i("TAR R3")
            self.i("TRA R1")
        return T

    def operands(self, a, b, OT, mem_ok=False):
        """Leave a in A(/R3) and b in R1(/R2), or b as an immediate, or (mem_ok, 8-bit) b addressed by X.
        Returns ('imm', v), ('reg', None) or ('mem', None)."""
        sz = SIZE[OT]
        cb = cval(b, self.syms)
        if cb is not None:
            self.gen(a, OT)
            return ("imm", cb)
        fo = self.fast_operand(b, OT)
        if fo is not None:
            # DL-011: LD r,[IO:k] loads the operand without touching A, so a needs no PUSH/POP
            k, port = fo

            def load_b():
                if sz == 2:
                    self.i(f"LD R2,[IO:{hx(k + 1)}]")
                self.i(f"LD R1,[IO:{hx(k)}]")
            if self.simple(a):
                load_b()                 # same evaluation order as the generic path (b, then a)
                self.gen(a, OT)
            else:
                self.gen(a, OT)
                load_b()
            return ("reg", None)
        if mem_ok and self.mem_operand_ok(b, OT):
            if self.x_safe(a):
                self.emit_mem_addr(b)
                self.gen(a, OT)
                return ("mem", None)
            if not self.simple(a):
                self.gen(a, OT)
                self.i("TAR R1")
                self.emit_mem_addr(b)
                self.i("TRA R1")
                return ("mem", None)
        if self.simple(a):
            self.gen(b, OT)
            self.to_r12(sz)
            self.gen(a, OT)
            return ("reg", None)
        self.gen(a, OT)
        self.push_val(sz)
        self.gen(b, OT)
        self.to_r12(sz)
        self.pop_val(sz)
        return ("reg", None)

    def gen_bin(self, e, t):
        op = e.op
        if op in CMPOPS or op in ("AND", "OR"):
            return self.gen_logic_value(e)
        if op in ("EQV", "NEQV"):
            self.gen(e.a, "L")
            self.push_val(1)
            self.gen(e.b, "L")
            self.i("TAR R1")
            self.pop_val(1)
            self.i("XOR A,R1")
            if op == "EQV":
                self.i("XOR A,#1")
            return "L"
        T = t
        a, b = e.a, e.b
        if op in ("+", "*") and cval(a, self.syms) is not None and cval(b, self.syms) is None:
            a, b = b, a
        if op == "*" and T == "I2":
            cb = cval(b, self.syms)
            inner = None
            if a.k == "conv" and a.ty == "I2":
                inner = a.a
            elif a.k == "ref" and a.name == "INT2" and a.name not in self.syms and len(a.args) == 1:
                inner = a.args[0]
            if cb and cb & (cb - 1) == 0 and 1 <= cb.bit_length() - 1 <= 15 and inner is not None \
                    and self.typeof(inner) == "U1":
                self.gen(inner, "U1")
                self.zext_shift(cb.bit_length() - 1)
                return T
        OT = "I2" if op in ("/", "MOD") else T
        mode, v = self.operands(a, b, OT, mem_ok=op in ("+", "-") and SIZE[OT] == 1)
        self.arith(op, mode, v, T, OT)
        return T

    def arith(self, op, mode, v, T, OT):
        sz = SIZE[OT]
        mask = (1 << (8 * sz)) - 1
        if mode == "imm":
            v &= mask
            lo, hi = v & 0xFF, v >> 8
            if op in ("+", "-", "AND", "OR", "XOR") or True:
                pass
            alu = {"+": ("ADD", "ADC"), "-": ("SUB", "SBC")}
            if op in alu and sz == 1:
                self.i(f"{alu[op][0]} A,#{hx(lo)}")
                return
            if op in alu and sz == 2:
                if v == 0:
                    return
                self.i(f"{alu[op][0]} A,#{hx(lo)}")
                self.i("TAR R0")
                self.i("TRA R3")
                self.i(f"{alu[op][1]} A,#{hx(hi)}")
                self.i("TAR R3")
                self.i("TRA R0")
                return
            if op == "*" and v and v & (v - 1) == 0 and v.bit_length() - 1 <= (7 if sz == 1 else 15):
                self.shift_left(v.bit_length() - 1, sz)
                return
            if op == "*" and v == 0:
                self.i("LDI A,#0")
                if sz == 2:
                    self.i("LDI R3,#0")
                return
            self.i(f"LDI R1,#{hx(lo)}")
            if sz == 2:
                self.i(f"LDI R2,#{hx(hi)}")
        if op in ("+", "-"):
            ins, insc = ("ADD", "ADC") if op == "+" else ("SUB", "SBC")
            if mode == "mem":
                self.i(f"{ins} A,[X]")                  # DL-011: ALU A,[p]
            elif sz == 1:
                self.i(f"{ins} A,R1")
            else:
                self.i(f"{ins} A,R1")
                self.i("TAR R0")
                self.i(f"{insc} R3,R2")
                self.i("TAR R3")
                self.i("TRA R0")
        elif op == "*":
            if sz == 1:
                self.i("TAR R0")
                self.callp("mul8")
                self.i("TRA R2")
            else:
                self.callf("ntf_mul16")
        elif op in ("/", "MOD"):
            self.callf("ntf_divs16")
            if op == "MOD":
                self.i("TRA R1")
                self.i("MOV R3,R2")
        else:
            raise AssertionError(op)

    def zext_shift(self, k):
        """A (unsigned byte, zero-extended) << k as a 16-bit value in R3:A, 1 <= k <= 15."""
        if k >= 8:
            self.i("TAR R3")
            self.i("LDI A,#0")
            for _ in range(k - 8):
                self.i("TRA R3")
                self.i("SHL A")
                self.i("TAR R3")
            self.i("LDI A,#0")
            return
        r = 8 - k
        self.i("TAR R0")
        if r >= 4:
            self.i("SWAP A")
            self.i("AND A,#0x0F")
            r -= 4
        for _ in range(r):
            self.i("SHR A")
        self.i("TAR R3")
        self.i("TRA R0")
        self.i(f"AND A,#{hx(0xFF >> k)}")
        if k >= 4:
            self.i("SWAP A")
            k -= 4
        for _ in range(k):
            self.i("SHL A")

    def shift_left(self, n, sz):
        for _ in range(n):
            if sz == 1:
                self.i("SHL A")
            else:
                self.i("SHL A")
                self.i("TAR R0")
                self.i("TRA R3")
                self.i("ROL A")
                self.i("TAR R3")
                self.i("TRA R0")

    def bitop(self, op, a, b, T):
        """AND/OR/XOR of two integer expressions."""
        if op in ("AND", "OR", "XOR") and cval(a, self.syms) is not None and cval(b, self.syms) is None:
            a, b = b, a
        mode, v = self.operands(a, b, T, mem_ok=SIZE[T] == 1)
        sz = SIZE[T]
        if mode == "mem":
            self.i(f"{op} A,[X]")                       # DL-011: ALU A,[p]
        elif mode == "imm":
            v &= (1 << (8 * sz)) - 1
            self.i(f"{op} A,#{hx(v & 0xFF)}")
            if sz == 2:
                self.i("TAR R0")
                self.i("TRA R3")
                self.i(f"{op} A,#{hx(v >> 8)}")
                self.i("TAR R3")
                self.i("TRA R0")
        else:
            self.i(f"{op} A,R1")
            if sz == 2:
                self.i("TAR R0")
                self.i("TRA R3")
                self.i(f"{op} A,R2")
                self.i("TAR R3")
                self.i("TRA R0")
        return T

    # ---- conditions
    def gen_logic_value(self, e):
        Lf, Le = self.newlab(), self.newlab()
        self.jump_if(e, Lf, False)
        self.i("LDI A,#1")
        self.br("BRA", Le)
        self.lab(Lf)
        self.i("LDI A,#0")
        self.lab(Le)
        return "L"

    def gen_cmp(self, op, a, b, e):
        """Emit a comparison; returns (branch-if-true, branch-if-false) or ('T'/'F', None) when constant."""
        ta, tb = self.typeof(a), self.typeof(b)
        if "L" in (ta, tb):
            err("LOGICAL operands cannot be compared with relational operators (use .EQV. / .NEQV.)", e)
        ca, cb = cval(a, self.syms), cval(b, self.syms)
        if ca is not None and cb is not None:
            r = {"EQ": ca == cb, "NE": ca != cb, "LT": ca < cb, "LE": ca <= cb, "GT": ca > cb, "GE": ca >= cb}[op]
            return ("T" if r else "F", None)
        if op in ("GT", "LE") and cb is not None and ca is None:
            CT0 = self.common(ta, tb, a, b)
            if cb + 1 <= RANGE[CT0][1]:
                b = Node("num", b.line, b.col, v=cb + 1)
                cb = cb + 1
                op = {"GT": "GE", "LE": "LT"}[op]
        if op in ("GT", "LE"):
            a, b = b, a
            ta, tb = tb, ta
            ca, cb = cb, ca
            op = {"GT": "LT", "LE": "GE"}[op]
        CT = self.common(ta, tb, a, b)
        if CT == "I1" and op in ("EQ", "NE"):
            CT = "U1"
        res = {"EQ": ("BEQ", "BNE"), "NE": ("BNE", "BEQ"), "LT": ("BCC", "BCS"), "GE": ("BCS", "BCC")}[op]
        mode, v = self.operands(a, b, CT, mem_ok=CT in ("U1", "L"))
        if CT in ("U1", "L"):
            if mode == "imm" and v & 0xFF == 0 and op in ("EQ", "NE"):
                self.i("TST A,#0xFF")
            elif mode == "mem":
                self.i("CMP A,[X]")                     # DL-011: ALU A,[p]
            else:
                self.i(f"CMP A,#{hx(v & 0xFF)}" if mode == "imm" else "CMP A,R1")
        elif CT == "I1":
            if mode == "imm":
                self.i("XOR A,#0x80")
                self.i(f"CMP A,#{hx((v & 0xFF) ^ 0x80)}")
            else:
                self.i("XOR A,#0x80")
                self.i("TAR R0")
                self.i("TRA R1")
                self.i("XOR A,#0x80")
                self.i("TAR R1")
                self.i("TRA R0")
                self.i("CMP A,R1")
        else:
            v16 = (v & 0xFFFF) if mode == "imm" else 0
            if op in ("EQ", "NE"):
                if mode == "imm":
                    self.i(f"XOR A,#{hx(v16 & 0xFF)}")
                    self.i("TAR R0")
                    self.i("TRA R3")
                    self.i(f"XOR A,#{hx(v16 >> 8)}")
                else:
                    self.i("XOR A,R1")
                    self.i("TAR R0")
                    self.i("TRA R3")
                    self.i("XOR A,R2")
                self.i("OR A,R0")
            else:
                self.i("TAR R0")
                self.i("TRA R3")
                self.i("XOR A,#0x80")
                self.i("TAR R3")
                if mode == "imm":
                    self.i("TRA R0")
                    self.i(f"CMP A,#{hx(v16 & 0xFF)}")
                    self.i("TRA R3")
                    self.i(f"SBC A,#{hx((v16 >> 8) ^ 0x80)}")
                else:
                    self.i("TRA R2")
                    self.i("XOR A,#0x80")
                    self.i("TAR R2")
                    self.i("TRA R0")
                    self.i("CMP A,R1")
                    self.i("TRA R3")
                    self.i("SBC A,R2")
        return res

    def jump_if(self, e, label, sense):
        """Jump to label when condition e evaluates to `sense`; fall through otherwise."""
        k = e.k
        if k == "paren":
            return self.jump_if(e.a, label, sense)
        t = self.typeof(e)
        if t != "L":
            err("a LOGICAL expression is required here", e)
        c = cval(e, self.syms)
        if c is not None and e.k in ("bool",):
            if bool(c) == sense:
                self.br("BRA", label)
            return
        if k == "un" and e.op == "NOT":
            return self.jump_if(e.a, label, not sense)
        if k == "bin" and e.op in ("AND", "OR"):
            if (e.op == "AND") != sense:
                # AND/false or OR/true: either operand decides
                self.jump_if(e.a, label, sense)
                self.jump_if(e.b, label, sense)
            else:
                skip = self.newlab()
                self.jump_if(e.a, skip, not sense)
                self.jump_if(e.b, label, sense)
                self.lab(skip)
            return
        if k == "bin" and e.op in CMPOPS:
            tb, fb = self.gen_cmp(e.op, e.a, e.b, e)
            if tb in ("T", "F"):
                if (tb == "T") == sense:
                    self.br("BRA", label)
                return
            self.br(tb if sense else fb, label)
            return
        if k == "ref" and e.name == "BTEST" and e.name not in self.syms:
            self.gen_btest(e)
            self.br("BNE" if sense else "BEQ", label)
            return
        self.gen(e, "L")
        self.i("TST A,#0xFF")
        self.br("BNE" if sense else "BEQ", label)

    # ---- intrinsics
    def gen_btest(self, e):
        a, n = e.args
        T = self.typeof(a)
        T = "I2" if T == "C" else T
        pos = const_int(n, self.syms, "BTEST bit position")
        if not 0 <= pos < 8 * SIZE[T]:
            err(f"bit position {pos} out of range for {TYNAME[T]}", e)
        self.gen(a, T)
        if pos >= 8:
            self.i("TRA R3")
        self.i(f"TST A,#{hx(1 << (pos % 8))}")

    def gen_intrinsic(self, e, t):
        nm, a = e.name, e.args
        if nm in ("IAND", "IOR", "IEOR"):
            return self.bitop({"IAND": "AND", "IOR": "OR", "IEOR": "XOR"}[nm], a[0], a[1], t)
        if nm == "MOD":
            return self.gen_bin(Node("bin", e.line, e.col, op="MOD", a=a[0], b=a[1]), t)
        if nm == "NOT":
            self.gen(a[0], t)
            self.i("XOR A,#0xFF")
            if SIZE[t] == 2:
                self.i("TAR R0")
                self.i("TRA R3")
                self.i("XOR A,#0xFF")
                self.i("TAR R3")
                self.i("TRA R0")
            return t
        if nm == "BTEST":
            return self.gen_logic_value(e)
        if nm in ("IBSET", "IBCLR"):
            pos = const_int(a[1], self.syms, f"{nm} bit position")
            if not 0 <= pos < 8 * SIZE[t]:
                err(f"bit position {pos} out of range for {TYNAME[t]}", e)
            self.gen(a[0], t)
            op, m = ("OR", 1 << (pos % 8)) if nm == "IBSET" else ("AND", 0xFF ^ (1 << (pos % 8)))
            if pos < 8:
                self.i(f"{op} A,#{hx(m)}")
            else:
                self.i("TAR R0")
                self.i("TRA R3")
                self.i(f"{op} A,#{hx(m)}")
                self.i("TAR R3")
                self.i("TRA R0")
            return t
        if nm == "ISHFT":
            return self.gen_ishft(e, t)
        if nm == "ISHFTC":
            return self.gen_ishftc(e, t)
        if nm in ("INT1", "UINT1", "INT2"):
            r = self.gen(a[0])
            if r == "L":
                err(f"{nm} of a LOGICAL", e)
            to = {"INT1": "I1", "UINT1": "U1", "INT2": "I2"}[nm]
            self.conv(r, to)
            return to
        if nm == "ABS":
            tmp = self.new_tmp(t)
            tv = self.varnode(tmp, e)
            self.stmt(Node("assign", e.line, e.col, target=tv, expr=a[0], label=None))
            cond = Node("bin", e.line, e.col, op="LT", a=tv, b=Node("num", e.line, e.col, v=0))
            neg = Node("assign", e.line, e.col, target=tv, expr=Node("un", e.line, e.col, op="NEG", a=tv), label=None)
            self.stmt(Node("if", e.line, e.col, arms=[(cond, [neg])], els=None, label=None))
            return self.gen(tv)
        if nm in ("MIN", "MAX"):
            tmp = self.new_tmp(t)
            tv = self.varnode(tmp, e)
            self.stmt(Node("assign", e.line, e.col, target=tv, expr=a[0], label=None))
            for x in a[1:]:
                cond = Node("bin", e.line, e.col, op="LT" if nm == "MIN" else "GT", a=x, b=tv)
                asg = Node("assign", e.line, e.col, target=tv, expr=x, label=None)
                self.stmt(Node("if", e.line, e.col, arms=[(cond, [asg])], els=None, label=None))
            return self.gen(tv)
        if nm == "LOC":
            x = a[0]
            if x.k not in ("var", "ref"):
                err("LOC needs a variable or array element", e)
            s = self.getsym(x) if x.k == "var" else self.lookup(x)
            if s.kind != "var":
                err(f"cannot take LOC of {s.name}", e)
            idx = x.args if x.k == "ref" else []
            if x.k == "ref" and not s.dims:
                err(f"'{s.name}' is not an array", x)
            if x.k == "var" and s.dims:
                idx = []
            self.addr_of(s, idx, x, whole=(x.k == "var"))
            return "I2"
        if nm == "PEEK":
            ca = cval(a[0], self.syms)
            if ca is not None:
                if not 0 <= ca <= 0xFFFF:
                    err("address out of range", e)
                self.load_loc(("fast", ca - 0xFF00) if ca >= 0xFF00 else ("abs", ca), 1)
            else:
                self.gen(a[0], "I2")
                self.i("TAR XL")
                self.i("MOV XH,R3")
                self.i("LD [X]")
            return "U1"
        if nm == "INP":
            k = const_int(a[0], self.syms, "INP port number")
            if not 0 <= k <= 0x1F:
                err("port number must be 0..0x1F", e)
            self.i(f"LD [IO:{hx(k)}]")
            return "U1"
        if nm == "RAND":
            self.callp("rand")
            return "U1"
        if nm == "MUL8":
            mode, v = self.operands(a[0], a[1], "U1")
            self.i("TAR R0")
            if mode == "imm":
                self.i(f"LDI R1,#{hx(v & 0xFF)}")
            self.callp("mul8")
            self.i("TRA R2")
            return "I2"
        err(f"internal: intrinsic {nm}", e)

    def addr_of(self, s, idx, node, whole):
        """Address of a variable/element as INTEGER*2 in A/R3."""
        if (s.dummy or s.ptr is not None) and (whole or not idx):
            self.gen(self.varnode(self.ptr_sym(s), node))
            self.touch(self.ptr_sym(s).storage)
            return
        if s.dummy or s.ptr is not None or (s.dims and idx and None in [cval(x, self.syms) for x in idx]):
            self.gen_addr(s, idx, node)
            return
        off = elem_index(s, [cval(x, self.syms) for x in idx], node) * SIZE[s.ty] if idx else 0
        self.const_load((s.storage.addr + s.off + off) & 0xFFFF, "I2")

    def gen_ishft(self, e, t):
        a, n = e.args
        sz = SIZE[t]
        cn = cval(n, self.syms)
        if cn is not None:
            self.gen(a, t)
            if abs(cn) >= 8 * sz:
                self.i("LDI A,#0")
                if sz == 2:
                    self.i("LDI R3,#0")
            elif cn >= 8 and sz == 2:
                self.i("TAR R3")
                self.i("LDI A,#0")
                for _ in range(cn - 8):
                    self.i("TRA R3")
                    self.i("SHL A")
                    self.i("TAR R3")
                if cn > 8:
                    self.i("LDI A,#0")
            elif cn >= 0:
                self.shift_left(cn, sz)
            elif cn <= -8 and sz == 2:
                self.i("TRA R3")
                self.i("LDI R3,#0")
                for _ in range(-cn - 8):
                    self.i("SHR A")
            else:
                for _ in range(-cn):
                    if sz == 1:
                        self.i("SHR A")
                    else:
                        self.i("TAR R0")
                        self.i("TRA R3")
                        self.i("SHR A")
                        self.i("TAR R3")
                        self.i("TRA R0")
                        self.i("ROR A")
            return t
        self.gen(a, t)
        if sz == 1:
            self.i("LDI R3,#0")
        self.push_val(2)
        self.gen(n, "I1")
        self.i("TAR R1")
        self.pop_val(2)
        self.callf("ntf_ishft")
        return t

    def gen_ishftc(self, e, t):
        a = e.args
        sz = SIZE[t]
        n = const_int(a[1], self.syms, "ISHFTC shift count")
        if len(a) == 3 and const_int(a[2], self.syms, "ISHFTC size") != 8 * sz:
            err(f"ISHFTC size must equal the operand width ({8 * sz})", e)
        k = n % (8 * sz)
        self.gen(a[0], t)
        for _ in range(k):
            if sz == 1:
                self.i("SHL A")
                self.i("ADC A,#0")
            else:
                for ins in ("TAR R0", "TRA R3", "SHL A", "TAR R1", "TRA R0", "ROL A", "TAR R0", "TRA R1", "ADC A,#0",
                            "TAR R3", "TRA R0"):
                    self.i(ins)
        return t

    # ---- calls
    def gen_call(self, node, name, args, is_func):
        ui = self.infos.get(name)
        if ui is None or ui.kind not in ("function", "subroutine"):
            err(f"unknown {'function' if is_func else 'subroutine'} '{name}'", node)
        if is_func and ui.kind != "function":
            err(f"'{name}' is a subroutine; use CALL", node)
        if not is_func and ui.kind != "subroutine":
            err(f"'{name}' is a function and cannot be CALLed", node)
        if len(args) != len(ui.args):
            err(f"{name} takes {len(ui.args)} argument(s), got {len(args)}", node)
        self.edges.append((self.unit.name, name, node))
        plans = [self.plan_arg(x, ui.syms[an], node, k + 1) for k, (x, an) in enumerate(zip(args, ui.args))]
        for k, (p, an) in enumerate(zip(plans, ui.args)):
            f = ui.syms[an]
            if self.counting:
                site = self.prog.argsites.setdefault((name, k), {})
                site["dyn" if p[0] != "const" else p[2]] = (f.slot, p[1] if p[0] == "const" else None)
            elif (name, k) in self.prog.hoist:
                continue                 # constant slot: written once at start-up
            floc = self.loc_of(f.slot)
            self.touch(f.slot)
            if p[0] == "const":
                self.const_load(p[1](), "I2")
            else:
                self.load_loc(self.loc_of(p[1]), 2)
            self.store_loc(floc, 2)
        self.i(f"CALLF {ui.label}")
        return ui.rtype if is_func else None

    def plan_arg(self, a, f, node, pos):
        while a.k == "paren" and a.a.k in ("var", "ref"):
            pass
            break
        s = None
        if a.k == "var":
            s = self.getsym(a)
        elif a.k == "ref" and self.syms.get(a.name) is not None and self.syms[a.name].dims:
            s = self.syms[a.name]
        if s is not None and s.kind == "var":
            if s.ty != f.ty:
                err(f"argument {pos}: type {TYNAME[s.ty]} does not match dummy argument "
                    f"'{f.name}' ({TYNAME[f.ty]})", a)
            whole = a.k == "var"
            if f.dims is None and whole and s.dims:
                err(f"argument {pos}: array passed to scalar dummy '{f.name}'", a)
            if f.dims is not None and not s.dims:
                err(f"argument {pos}: scalar passed to array dummy '{f.name}'", a)
            idx = [] if whole else a.args
            static = not s.dummy and s.ptr is None
            if static and (whole or all(cval(x, self.syms) is not None for x in idx)):
                self.touch(s.storage)
                off = elem_index(s, [cval(x, self.syms) for x in idx], a) * SIZE[s.ty] if idx else 0
                return ("const", lambda s=s, off=off: s.storage.addr + s.off + off, ("v", s.storage.name, s.off + off))
            self.addr_of(s, idx, a, whole)
            tmp = self.prog.tmp(f"argtmp{self.next_tmp()}", 2)
            self.touch(tmp)
            self.store_loc(self.loc_of(tmp), 2)
            return ("tmp", tmp)
        # expression: pass a temporary holding the value (no copy-out)
        t = self.typeof(a)
        if (t == "L") != (f.ty == "L"):
            err(f"argument {pos}: type does not match dummy argument '{f.name}' ({TYNAME[f.ty]})", a)
        if f.dims is not None:
            err(f"argument {pos}: an array is required for dummy '{f.name}'", a)
        self.gen(a, f.ty)
        tmp = self.prog.tmp(f"argtmp{self.next_tmp()}", SIZE[f.ty])
        self.touch(tmp)
        self.store_loc(self.loc_of(tmp), SIZE[f.ty])
        return ("const", lambda tmp=tmp: tmp.addr, ("t", tmp.name))

    def next_tmp(self):
        self.tmpn += 1
        return self.tmpn

    # ---- statements
    def block(self, stmts):
        for s in stmts:
            self.stmt(s)

    def ulab(self, n):
        return f"{self.unit.label}_{n}"

    def stmt(self, s):
        self.curnode = s
        lb = getattr(s, "label", None)
        if lb is not None:
            self.lab(self.ulab(lb))
            self.unit.defined_labels.add(lb)
        getattr(self, "s_" + s.k)(s)

    def is_static(self, s):
        return not s.dummy and s.ptr is None

    def s_assign(self, s):
        t = s.target
        sym = self.getsym(t) if t.k == "var" else self.lookup(t)
        if sym.kind == "const":
            err(f"cannot assign to PARAMETER '{sym.name}'", t)
        idx = t.args if t.k == "ref" else []
        if t.k == "ref" and not sym.dims:
            err(f"'{sym.name}' is not an array", t)
        if t.k == "var" and sym.dims:
            err(f"array '{sym.name}' assigned without subscripts", t)
        lt = sym.ty
        rt = self.typeof(s.expr)
        if (lt == "L") != (rt == "L"):
            err(f"cannot assign {TYNAME[rt]} to {TYNAME[lt]} '{sym.name}'", s)
        sz = SIZE[lt]
        direct = sym.kind == "port" or (self.is_static(sym) and all(cval(x, self.syms) is not None for x in idx))
        if t.k == "var" and lt == "I2" and self.step_fast16(sym, s.expr):
            return
        if not direct and self.x_safe(s.expr):
            # the value needs only A/R3 and no X: compute the address first, no PUSH/POP round trip
            loc = self.elem_loc(sym, idx, t)
            self.gen(s.expr, lt)
            if sym.kind != "port" and sym.storage is not None:
                self.touch(sym.storage)
            self.store_loc(loc, sz)
            return
        if not direct and self.addr_rfree(sym, idx, t):
            # DL-011 ST r,[p]: park the value in R1 (and R3) while the address is built; no PUSH/POP
            self.gen(s.expr, lt)
            self.i("TAR R1")
            loc = self.elem_loc(sym, idx, t)
            if loc[0] != "x":
                raise AssertionError("rfree store")
            if sym.storage is not None:
                self.touch(sym.storage)
            if sz == 1:
                self.i("ST R1,[X]")
            else:
                self.i("ST R1,[X+]")
                self.i("ST R3,[X]")
            return
        self.gen(s.expr, lt)
        if direct:
            loc = self.elem_loc(sym, idx, t)
        else:
            self.push_val(sz)
            loc = self.elem_loc(sym, idx, t)
            self.pop_val(sz)
        if sym.kind != "port" and sym.storage is not None:
            self.touch(sym.storage)
        self.store_loc(loc, sz)

    def step_fast16(self, sym, expr):
        """v = v +/- constant for an INTEGER*2 fast-page scalar: LD/ADD/ST per byte, the carry rides through
        LD and ST (DL-011 keeps flags on LD r / ST). Returns True when code was emitted."""
        if sym.kind != "var" or sym.dims or sym.dummy or sym.ptr is not None or sym.storage is None:
            return False
        loc = self.loc_of(sym.storage, sym.off)
        if loc[0] != "fast" or (self.ywalk is not None and sym is self.ywalk):
            return False
        e = self.strip_paren(expr)
        if e.k != "bin" or e.op not in ("+", "-") or self.typeof(e) != "I2":
            return False
        a, b = self.strip_paren(e.a), self.strip_paren(e.b)
        if a.k == "var" and self.getsym(a) is sym and cval(b, self.syms) is not None:
            c = cval(b, self.syms)
        elif e.op == "+" and b.k == "var" and self.getsym(b) is sym and cval(a, self.syms) is not None:
            c = cval(a, self.syms)
        else:
            return False
        c &= 0xFFFF
        if c == 0:
            return True
        k = loc[1]
        ins, insc = ("ADD", "ADC") if e.op == "+" else ("SUB", "SBC")
        self.touch(sym.storage)
        self.i(f"LD [IO:{hx(k)}]")
        self.i(f"{ins} A,#{hx(c & 0xFF)}")
        self.i(f"ST [IO:{hx(k)}]")
        self.i(f"LD [IO:{hx(k + 1)}]")
        self.i(f"{insc} A,#{hx(c >> 8)}")
        self.i(f"ST [IO:{hx(k + 1)}]")
        return True

    def s_continue(self, s):
        pass

    def s_goto(self, s):
        self.used_labels.setdefault(self.unit.name, {})[s.target] = s
        self.br("BRA", self.ulab(s.target))

    def s_exit(self, s):
        if not self.loops:
            err("EXIT outside a DO loop", s)
        self.br("BRA", self.loops[-1][0])

    def s_cycle(self, s):
        if not self.loops:
            err("CYCLE outside a DO loop", s)
        self.br("BRA", self.loops[-1][1])

    def s_return(self, s):
        if self.unit.kind == "program":
            self.i("HLT")
        else:
            self.br("BRA", self.unit.label + "_end")

    def s_stop(self, s):
        self.i("HLT")

    def s_asm(self, s):
        for ln in s.lines:
            def sub(m):
                if self.counting:
                    return "0"
                nm = m.group(1).upper()
                sym = self.syms.get(nm)
                if sym is None or sym.kind not in ("var", "port"):
                    err(f"ASM: unknown variable {{{m.group(1)}}}", s)
                if sym.kind == "port":
                    return hx(sym.port) if m.group(2) else hx(0xFF00 + sym.port)
                if sym.storage is None:
                    err(f"ASM: {{{nm}}} has no static address", s)
                a = sym.storage.addr + sym.off
                if m.group(2):
                    if not 0xFF20 <= a <= 0xFFFF:
                        err(f"ASM: {{{nm}.io}} is not in the fast page", s)
                    return hx(a - 0xFF00)
                return f"0x{a:04X}"
            ln = re.sub(r"\{(\w+)(\.io)?\}", sub, ln)
            self.out.append("        " + ln.strip() if not re.match(r"^\s*[A-Za-z_.][\w.]*:", ln) else ln.rstrip())

    def strlabel(self, text):
        if text not in self.strs:
            self.strs[text] = f"S_{len(self.strs)}"
        return self.strs[text]

    def s_print(self, s):
        for it in s.items:
            if it.k == "str":
                self.i(f"LDP X,#{self.strlabel(it.v)}")
                self.callp("puts")
            else:
                t = self.typeof(it)
                if t == "L":
                    self.gen(it, "L")
                    self.i("LDI R3,#0")
                else:
                    self.gen(it, "I2")
                self.callf("ntf_putdec")
        self.callf("ntf_newline")

    def s_call(self, s):
        nm, a = s.name, s.args
        if nm in INTRINSIC_SUBS and nm not in self.infos:
            return self.call_intrinsic(s)
        self.gen_call(s, nm, a, False)

    def call_intrinsic(self, s):
        nm, a = s.name, s.args
        need = {"POKE": 2, "OUTP": 2, "GOTOXY": 2, "PUTC": 1, "PUTS": 1, "PUTHEX": 1, "VWAIT": 0}[nm]
        if len(a) != need:
            err(f"{nm} takes {need} argument(s)", s)
        if nm == "POKE":
            ca = cval(a[0], self.syms)
            if ca is not None:
                self.gen(a[1], "U1")
                self.store_loc(("fast", ca - 0xFF00) if ca >= 0xFF00 else ("abs", ca), 1)
            else:
                self.gen(a[1], "U1")
                self.push_val(1)
                self.gen(a[0], "I2")
                self.i("TAR XL")
                self.i("MOV XH,R3")
                self.pop_val(1)
                self.i("ST [X]")
        elif nm == "OUTP":
            k = const_int(a[0], self.syms, "OUTP port number")
            if not 0 <= k <= 0x1F:
                err("port number must be 0..0x1F", s)
            self.gen(a[1], "U1")
            self.i(f"ST [IO:{hx(k)}]")
        elif nm == "GOTOXY":
            mode, v = self.operands(a[0], a[1], "U1")
            if mode == "imm":
                self.i(f"LDI R1,#{hx(v & 0xFF)}")
            self.i("TAR R0")
            self.callp("gotoxy")
        elif nm in ("PUTC", "PUTHEX"):
            self.gen(a[0], "U1")
            self.callp(nm.lower())
        elif nm == "VWAIT":
            self.callp("vwait")
        elif nm == "PUTS":
            if a[0].k == "str":
                self.i(f"LDP X,#{self.strlabel(a[0].v)}")
            else:
                self.gen(a[0], "I2")
                self.i("TAR XL")
                self.i("MOV XH,R3")
            self.callp("puts")

    def s_if(self, s):
        if len(s.arms) == 1 and s.els is None and len(s.arms[0][1]) == 1 and \
                s.arms[0][1][0].k in ("exit", "cycle", "goto") and getattr(s.arms[0][1][0], "label", None) is None:
            st = s.arms[0][1][0]
            if st.k == "goto":
                self.used_labels.setdefault(self.unit.name, {})[st.target] = st
                tgt = self.ulab(st.target)
            else:
                if not self.loops:
                    err(f"{st.k.upper()} outside a DO loop", st)
                tgt = self.loops[-1][0 if st.k == "exit" else 1]
            self.jump_if(s.arms[0][0], tgt, True)
            return
        end = self.newlab()
        for n, (cond, body) in enumerate(s.arms):
            nxt = self.newlab()
            self.jump_if(cond, nxt, False)
            self.block(body)
            if n < len(s.arms) - 1 or s.els is not None:
                self.br("BRA", end)
            self.lab(nxt)
        if s.els is not None:
            self.block(s.els)
        self.lab(end)

    def s_dowhile(self, s):
        top, end, test = self.newlab("W"), self.newlab("E"), self.newlab("WT")
        if s.cond is None:
            self.lab(top)
            self.loops.append((end, top))
        else:
            self.br("BRA", test)
            self.lab(top)
            self.loops.append((end, test))
        self.weight = min(self.weight * 8, 512)
        self.block(s.body)
        self.weight = max(self.weight // 8, 1)
        self.loops.pop()
        if s.cond is None:
            self.br("BRA", top)
        else:
            self.lab(test)
            self.jump_if(s.cond, top, True)
        self.lab(end)

    def s_select(self, s):
        t = self.typeof(s.sel)
        if t == "L":
            err("SELECT CASE needs an integer expression", s)
        ST = "I2" if t == "C" else t
        tmp = self.new_tmp(ST)
        tv = self.varnode(tmp, s)
        self.stmt(Node("assign", s.line, s.col, target=tv, expr=s.sel, label=None))
        end = self.newlab("SE")
        labs = [self.newlab("SC") for _ in s.cases]
        default = None
        for (items, body), lb in zip(s.cases, labs):
            if items is None:
                default = lb
                continue
            for kind, lo, hi in items:
                mk = lambda op, x, y: Node("bin", s.line, s.col, op=op, a=x, b=y)
                if kind == "val":
                    c = mk("EQ", tv, lo)
                elif lo is not None and hi is not None:
                    c = mk("AND", mk("GE", tv, lo), mk("LE", tv, hi))
                elif lo is not None:
                    c = mk("GE", tv, lo)
                else:
                    c = mk("LE", tv, hi)
                self.jump_if(c, lb, True)
        self.br("BRA", default or end)
        for (items, body), lb in zip(s.cases, labs):
            self.lab(lb)
            self.block(body)
            self.br("BRA", end)
        self.lab(end)

    def s_do(self, s):
        sym = self.syms.get(s.var)
        if sym is None:
            err(f"loop variable '{s.var}' is not declared (IMPLICIT NONE)", s.vtok)
        if sym.kind != "var" or sym.dims or sym.ty == "L":
            err(f"loop variable '{s.var}' must be an integer scalar variable", s.vtok)
        v = self.varnode(sym, s)
        num = lambda x: Node("num", s.line, s.col, v=x)
        mk = lambda op, x, y: Node("bin", s.line, s.col, op=op, a=x, b=y)
        i2 = lambda x: Node("conv", s.line, s.col, ty="I2", a=x)
        step = s.step if s.step is not None else num(1)
        cs = cval(step, self.syms)
        if cs == 0:
            err("DO step cannot be zero", s)
        if self.typeof(step) == "L":
            err("DO step must be an integer", s)
        self.stmt(Node("assign", s.line, s.col, target=v, expr=s.a, label=None))
        stepn = num(cs) if cs is not None else None
        if cs is None:
            stp = self.new_tmp("I2")
            stepn = self.varnode(stp, s)
            self.stmt(Node("assign", s.line, s.col, target=stepn, expr=step, label=None))
        ca, cb = cval(s.a, self.syms), cval(s.b, self.syms)
        top, cont, end = self.newlab("D"), self.newlab("DC"), self.newlab("DE")
        if ca is not None and cb is not None and cs is not None:
            q = cb - ca + cs
            n = abs(q) // abs(cs) * (1 if (q < 0) == (cs < 0) else -1)
            if n <= 0:
                return
            csz = 1 if n <= 255 else 2
            cnt = self.new_tmp("U1" if csz == 1 else "I2")
            self.const_load(n, "U1" if csz == 1 else "I2")
            self.touch(cnt.storage, 2)
            self.store_loc(self.loc_of(cnt.storage), csz)
        else:
            cnt = self.new_tmp("I2")
            if cs == 1:
                nx = mk("+", mk("-", i2(s.b), i2(s.a)), num(1))
            elif cs == -1:
                nx = mk("+", mk("-", i2(s.a), i2(s.b)), num(1))
            else:
                nx = mk("/", mk("+", mk("-", i2(s.b), i2(s.a)), i2(stepn)), i2(stepn))
            cv = self.varnode(cnt, s)
            self.stmt(Node("assign", s.line, s.col, target=cv, expr=nx, label=None))
            self.jump_if(mk("LE", cv, num(0)), end, True)
            csz = 2
        walk_info = self.find_ywalk(s.body)
        if walk_info is not None:
            self.ywalk_enter(walk_info)
        self.lab(top)
        self.loops.append((end, cont))
        self.weight = min(self.weight * 8, 512)
        if walk_info is not None:
            self.block([st for st in s.body if st is not walk_info[2]])
        else:
            self.block(s.body)
        self.weight = max(self.weight // 8, 1)
        self.loops.pop()
        self.lab(cont)
        self.stmt(Node("assign", s.line, s.col, target=v, expr=mk("+", v, stepn), label=None))
        loc = self.loc_of(cnt.storage)
        self.touch(cnt.storage, 3)
        if csz == 1:
            self.load_loc(loc, 1)
            self.i("SUB A,#1")
            self.store_loc(loc, 1)
        else:
            k, base = loc
            lo = ("fast", base) if k == "fast" else ("abs", base)
            self.load_loc(lo, 1)
            self.i("SUB A,#1")
            self.store_loc(lo, 1)
            self.i("TAR R0")
            hi = (k, base + 1)
            self.load_loc(hi, 1)
            self.i("SBC A,#0")
            self.store_loc(hi, 1)
            self.i("OR A,R0")
        self.br("BNE", top)
        self.lab(end)
        if walk_info is not None:
            self.ywalk_leave(walk_info)

    def find_ywalk(self, body):
        """Pointer-walk idiom: a loop body that touches the pointee scalar of a Cray pointer p exactly once
        (in one top-level assignment) and ends its use of p with the top-level statement 'p = p + 1'.
        Then p lives in Y and the access becomes LD/ST [Y+]. Returns (pointee, pointer, increment stmt)."""
        if self.ywalk is not None:
            return None
        nodes = list(walk(body))
        if any(n.k in ("exit", "cycle", "goto", "return", "stop", "asm") for n in nodes) or \
                any(getattr(n, "label", None) is not None for n in nodes):
            return None
        for st in body:
            if st.k == "assign" and st.target.k == "var" and st.expr.k == "bin" and st.expr.op == "+" \
                    and st.expr.a.k == "var" and st.expr.a.name == st.target.name and st.expr.b.k == "num" \
                    and st.expr.b.v == 1:
                p = self.syms.get(st.target.name)
                if p is None or not p.pointer_var or p.dummy:
                    continue
                pointees = [x for x in self.syms.values() if x.ptr is p]
                if len(pointees) != 1 or pointees[0].dims or SIZE[pointees[0].ty] != 1:
                    continue
                q = pointees[0]
                prefs = [n for n in nodes if n.k in ("var", "ref") and n.name == p.name]
                qrefs = [n for n in nodes if n.k in ("var", "ref") and n.name == q.name]
                if len(prefs) != 2 or len(qrefs) != 1 or qrefs[0].k != "var":
                    continue
                # the pointee reference must sit in a top-level assignment before the increment
                idx_inc = body.index(st)
                host = [b for b in body[:idx_inc] if b.k == "assign" and any(n is qrefs[0] for n in walk(b))]
                if len(host) != 1 or any(n.k in ("call", "ref") and n.k == "ref" and n.name not in self.syms
                                         and n.name not in INTRINSIC_FUNCS for n in walk(host[0])):
                    continue
                return (q, p, st)
        return None

    def ywalk_enter(self, info):
        q, p, _ = info
        if self.unit.kind != "program":
            self.i("PUSH Y")
        self.gen(self.varnode(p), "I2")
        self.touch(p.storage)
        self.i("TAR YL")
        self.i("MOV YH,R3")
        self.ywalk = q
        self.ywalks += 1

    def ywalk_leave(self, info):
        q, p, _ = info
        self.ywalk = None
        self.i("TRA YL")
        self.i("MOV R3,YH")
        self.store_loc(self.loc_of(p.storage), 2)
        if self.unit.kind != "program":
            self.i("POP Y")

    # ---- units and program
    def gen_unit(self, ui):
        self.unit, self.syms = ui, ui.syms
        self.loops = []
        self.weight = 1
        n = ui.node
        if ui.kind != "program":
            self.lab(ui.label)
        self.block(n.body)
        if ui.kind == "program":
            self.i("HLT")
        else:
            self.lab(ui.label + "_end")
            if ui.kind == "function":
                self.touch(ui.result.storage)
                self.load_loc(self.loc_of(ui.result.storage), SIZE[ui.result.ty])
            self.i("RET")
        used = self.used_labels.get(ui.name, {})
        for lb, node in used.items():
            if lb not in ui.defined_labels:
                err(f"GOTO to undefined label {lb}", node)

    def run(self, order):
        for ui in order:
            ui.defined_labels = set()
            self.gen_unit(ui)


# ---------------------------------------------------------------------
# placement, peephole, runtime chunks, assembly
# ---------------------------------------------------------------------
def place(prog):
    occ = bytearray(0x100)           # fast page occupancy (index = k)
    ram_fixed = []
    for st in prog.storages:
        st.fast = False
    for st in prog.storages:
        if st.fixed is not None:
            a = st.fixed
            if 0xFF20 <= a <= 0xFFFF and a + st.size <= 0x10000:
                st.fast, st.addr = True, a
                for k in range(a - 0xFF00, a - 0xFF00 + st.size):
                    if occ[k]:
                        err(f"AT({a:#06x}) object '{st.name}' overlaps another fixed object")
                    occ[k] = 1
            elif 0x8100 <= a and a + st.size <= RAM_LIMIT + 0x100:
                st.addr = a
                for (b, e, nm) in ram_fixed:
                    if a < e and b < a + st.size:
                        err(f"AT({a:#06x}) object '{st.name}' overlaps '{nm}'")
                ram_fixed.append((a, a + st.size, st.name))
            else:
                err(f"AT({a:#06x}) for '{st.name}' is outside RAM 0x8100-0xFEFF and the fast page")
            st.placed = True
    for k in range(0xE8, 0x100):
        occ[k] = 1

    def alloc_fast(st):
        n = st.size
        for k in range(FAST_LO, FAST_HI + 2 - n):
            if not any(occ[k:k + n]):
                for j in range(k, k + n):
                    occ[j] = 1
                st.fast, st.addr, st.placed = True, 0xFF00 + k, True
                return True
        return False

    for st in prog.storages:
        if not st.placed and st.fast_req:
            if not alloc_fast(st):
                err(f"no room in the fast page for FAST object '{st.name}' ({st.size} bytes)")
    cands = [s for s in prog.storages if not s.placed and s.size <= 2]
    cands.sort(key=lambda s: -s.use)
    for st in cands:
        alloc_fast(st)
    ram = RAM_BASE
    for st in prog.storages:
        if st.placed:
            continue
        while True:
            hit = [e for (b, e, nm) in ram_fixed if ram < e and b < ram + st.size]
            if not hit:
                break
            ram = max(hit)
        st.addr, st.placed = ram, True
        ram += st.size
        if ram > RAM_LIMIT:
            err("out of RAM for variables")


def peephole(lines):
    """Conservative adjacent-instruction clean-ups. Returns (lines, removed)."""
    def mn(l):
        if not l.startswith("        "):
            return None
        return l.split(None, 1)[0] if l.strip() else None

    removed = 0
    changed = True
    while changed:
        changed = False
        out = []
        i = 0
        n = len(lines)
        while i < n:
            l = lines[i]
            nxt = lines[i + 1] if i + 1 < n else ""
            nn = lines[i + 2] if i + 2 < n else ""
            s, sn = l.strip(), nxt.strip()
            # TRA Rn ; TAR Rn  -> TRA Rn
            if s.startswith("TRA ") and sn == "TAR " + s[4:] and mn(nxt):
                out.append(l)
                i += 2
                removed += 1
                changed = True
                continue
            # TAR Rn ; TRA Rn -> TAR Rn   (flags: only if nothing reads Z/N next)
            if s.startswith("TAR ") and sn == "TRA " + s[4:] and mn(nxt) and mn(nn) and mn(nn) not in Z_READERS:
                out.append(l)
                i += 2
                removed += 1
                changed = True
                continue
            # ST [IO:k] ; LD [IO:k]   (fast RAM only: k < 0x20 is a port, whose read is a different
            # register with possible side effects, so the read must stay)
            if s.startswith("ST [IO:") and sn == "LD " + s[3:] and mn(nn) and mn(nn) not in Z_READERS \
                    and io_fast_ram(s[3:]):
                out.append(l)
                i += 2
                removed += 1
                changed = True
                continue
            # LD [IO:k] ; TAR r ; <LD [..] | LDI A,..>  ->  LD r,[IO:k]   (DL-011; A is overwritten next)
            if s.startswith("LD [IO:") and sn.startswith("TAR ") and mn(nxt) and mn(nn) and \
                    (nn.strip().startswith("LD [") or nn.strip().startswith("LDI A,")):
                out.append(f"        LD {sn[4:]},{s[3:]}")
                i += 2
                removed += 1
                changed = True
                continue
            # PUSH x ; POP x
            if s.startswith("PUSH ") and sn == "POP " + s[5:] and mn(nn) and mn(nn) not in Z_READERS:
                i += 2
                removed += 2
                changed = True
                continue
            # BRA L ; L:
            if s.startswith("BRA ") and nxt.strip() == s[4:] + ":" and not nxt.startswith(" "):
                i += 1
                removed += 1
                changed = True
                continue
            # TST A,#0xFF when the last instruction that wrote A already set Z/N
            if s == "TST A,#0xFF" and out:
                j = len(out) - 1
                ok = False
                while j >= 0 and out[j].startswith("        "):
                    pm = out[j].split(None, 1)
                    m0, rest = pm[0], (pm[1] if len(pm) > 1 else "")
                    if m0 in ("ST", "TAR", "MOV", "PUSH") or (m0 == "LDI" and not rest.startswith("A,")) \
                            or (m0 == "LD" and "," in rest):       # LD r,[IO:k] (DL-011) never writes A
                        j -= 1
                        continue
                    ok = m0 in ("LD", "TRA", "ADD", "ADC", "SUB", "SBC", "AND", "OR", "XOR", "SHL", "SHR", "ROL",
                                "ROR", "SWAP") or (m0 == "LDI" and rest.startswith("A,"))
                    break
                if ok:
                    i += 1
                    removed += 1
                    changed = True
                    continue
            out.append(l)
            i += 1
        lines = out
    return lines, removed


def read_runtime(path):
    chunks, cur = {}, None
    for ln in Path(path).read_text().splitlines():
        m = re.match(r";;; ROUTINE (\S+)(.*)$", ln)
        if m:
            cur = m.group(1)
            toks = m.group(2).split()
            chunks[cur] = {"deps": [t for t in toks if t != "stdlib"], "stdlib": "stdlib" in toks, "lines": []}
        elif cur:
            chunks[cur]["lines"].append(ln)
        else:
            chunks.setdefault("__header", {"lines": []})["lines"].append(ln)
    return chunks


BR_RE = re.compile(r"^(\s+)(BEQ|BNE|BCS|BCC|BMI|BPL|BRA)\s+(\S+)\s*(;.*)?$")
LONG = {"BEQ": "BEQF", "BNE": "BNEF", "BCS": "BCSF", "BCC": "BCCF", "BMI": "BMIF", "BPL": "BPLF", "BRA": "BRAF"}
MACROS = """        MACRO CALLF t
        LDI XH,#hi(t)
        LDI XL,#lo(t)
        CALL X
        ENDM
"""


def compile_program(src, fname="<input>", lib_dir=None, include_path=None, want_stats=False):
    try:
        return _compile_program(src, fname, lib_dir, include_path, want_stats)
    except RecursionError as ex:      # e.g. 150 nested parentheses, a 1000-term sum: an error, not a crash
        line, col = _deepest_position(ex.__traceback__)
        raise NtfError("expression or statement nested too deeply for the compiler", line, col) from None


def _deepest_position(tb):
    """(line, col) of the innermost node or token held by a frame of a traceback; (1, 1) if none."""
    frames = []
    while tb is not None:
        frames.append(tb.tb_frame)
        tb = tb.tb_next
    for f in reversed(frames):
        for v in f.f_locals.values():
            if isinstance(v, Node) and v.line > 0:
                return v.line, max(v.col, 1)
            if isinstance(v, tuple) and len(v) == 4 and v[0] in ("int", "id", "str", "op", "dot") \
                    and isinstance(v[2], int) and v[2] > 0:
                return v[2], max(v[3], 1)
    return 1, 1


def _compile_program(src, fname, lib_dir, include_path, want_stats):
    lib_dir = Path(lib_dir or ROOT / "lib")
    units = Parser(src).parse_file()
    flat = []
    for u in units:
        flat.append(u)
        flat.extend(getattr(u, "internal", []))
    prog = Prog()
    infos, order, main = {}, [], None
    for u in flat:
        if u.name in infos or u.name in prog.modules:
            err(f"program unit '{u.name}' defined twice", u)
        if u.kind in ("subroutine", "function") and (u.name in INTRINSIC_FUNCS or u.name in INTRINSIC_SUBS):
            err(f"'{u.name}' is an intrinsic name and cannot be redefined", u)
        ui = analyze_unit(prog, u)
        if u.kind == "module":
            prog.modules[u.name] = ui.syms
            continue
        infos[u.name] = ui
        if u.kind == "program":
            if main is not None:
                err("more than one PROGRAM unit", u)
            main = ui
        else:
            order.append(ui)
    if main is None:
        err("no PROGRAM unit", line=1, col=1)
    order = [main] + order
    g1 = Gen(prog, infos, True, lib_dir)
    g1.run(order)
    check_recursion(g1.edges)
    for site, d_ in prog.argsites.items():
        if len(d_) == 1 and "dyn" not in d_:
            prog.hoist[site] = next(iter(d_.values()))
    place(prog)
    g = Gen(prog, infos, False, lib_dir)
    g.run(order)
    body, removed = peephole(g.out)
    # start-up: stack, optional stdlib init, DATA
    g.out = []
    init_lines_for(g, prog)
    init = g.out
    init, removed2 = peephole(init)
    removed += removed2
    rtchunks = read_runtime(lib_dir / "ntf_rt.asm")
    need, work = [], list(g.rt)
    while work:
        r = work.pop()
        if r in need:
            continue
        if r not in rtchunks:
            raise AssertionError("missing runtime routine " + r)
        need.append(r)
        work.extend(rtchunks[r]["deps"])
        if rtchunks[r]["stdlib"]:
            g.stdlib = True
    need.sort()
    lines = [f"; generated by ntf.py from {Path(fname).name}", MACROS.rstrip("\n")]
    lines += rtchunks["__header"]["lines"] if g.rt else []
    lines += ["        ORG 0x0000", "        LDP  X,#0xFEFF", "        MOV  SP,X", "        BRA  ntf_start",
              "        ORG 0x0008", "        RTI", "        ORG 0x0010", "        RTI", "        ORG 0x0018",
              "ntf_start:"]
    if g.stdlib:
        lines.append("        CALLP sl_init")
    lines += init + body
    if g.strs or g.rodata:
        lines.append("        ALIGN 2")
    for text, lb in g.strs.items():
        lines.append(f"{lb}:")
        for ch in [text[k:k + 8] for k in range(0, len(text), 8)]:
            lines.append("        DB " + ", ".join(str(ord(c)) for c in ch))
        lines.append("        DB 0")
    for lb, data in g.rodata:
        lines.append(f"{lb}:")
        for k in range(0, len(data), 8):
            lines.append("        DB " + ", ".join(str(b) for b in data[k:k + 8]))
    lines.append("        ALIGN 2")
    for r in need:
        lines += rtchunks[r]["lines"]
    if g.stdlib:
        lines.append("        ORG 0x8000")
        lines.append(f'        INCLUDE "{include_path or (lib_dir / "stdlib.asm")}"')
    # symbol table as comments
    sym = []
    for st in prog.storages:
        sym.append(f"; var {st.name:<24} {'fast' if st.fast else 'ram '} {st.addr:#06x} size {st.size} uses {st.use}")
    lines[2:2] = sym
    info = {"peephole_removed": removed, "stdlib": g.stdlib, "runtime": need, "storages": prog.storages}
    return lines, info


def init_lines_for(g, prog):
    for site, (slot, fn) in sorted(prog.hoist.items()):
        v = fn() & 0xFFFF
        g.i(f"LDI A,#{hx(v & 0xFF)}")
        g.store_loc(g.loc_of(slot, 0), 1)
        g.i(f"LDI A,#{hx(v >> 8)}")
        g.store_loc(g.loc_of(slot, 1), 1)
    for st in prog.storages:
        if not st.init:
            continue
        data = [st.init.get(k, 0) for k in range(st.size)]
        if st.size <= 4:
            for k, v in enumerate(data):
                g.i(f"LDI A,#{hx(v)}")
                g.store_loc(g.loc_of(st, k), 1)
        else:
            lb = f"ntf_data{len(g.rodata)}"
            g.rodata.append((lb, data))
            g.i(f"LDI R0,#lo({lb})")
            g.i(f"LDI R1,#hi({lb})")
            a = st.addr
            g.i(f"LDI YH,#{hx(a >> 8)}")
            g.i(f"LDI YL,#{hx(a & 0xFF)}")
            g.i(f"LDI R2,#{hx(st.size & 0xFF)}")
            g.i(f"LDI R3,#{hx(st.size >> 8)}")
            g.callf("ntf_copy")


def check_recursion(edges):
    graph = {}
    for a, b, node in edges:
        graph.setdefault(a, []).append((b, node))
    state = {}

    def dfs(u, path):
        state[u] = 1
        for v, node in graph.get(u, []):
            if state.get(v) == 1:
                cyc = path[path.index(v):] + [v] if v in path else [u, v]
                err(f"recursion is not supported (static frames): {' -> '.join(cyc)}", node)
            if state.get(v) is None:
                dfs(v, path + [v])
        state[u] = 2

    for u in list(graph):
        if state.get(u) is None:
            dfs(u, [u])


def assemble_relaxed(lines, base_dir=None):
    """Assemble; branches that cross a 256-byte page become long branches (BxxF). A long branch whose
    own skip-branch would straddle a page boundary is moved to the next page with ALIGN 256."""
    import isaac_newtoast as d
    lines = "\n".join(lines).split("\n")
    long, pad = set(), set()
    while True:
        text_lines, phys = [], []
        for idx, l in enumerate(lines):
            m = BR_RE.match(l)
            if idx in pad:
                text_lines.append("        ALIGN 256")
                phys.append(idx)
            if m and idx in long:
                l = f"{m.group(1)}{LONG[m.group(2)]} {m.group(3)}"
            text_lines.append(l)
            phys.append(idx)
        text = "\n".join(text_lines) + "\n"
        try:
            mem, labels, listing = d.assemble(text, base_dir=base_dir)
            return mem, labels, listing, text, len(long), list(d.WARNINGS)
        except d.AsmError as ex:
            m = re.match(r"line (\d+): branch (\S+) crosses page", str(ex))
            if not m:
                raise
            idx = phys[int(m.group(1)) - 1]
            if m.group(2) in LONG.values() and "internal skip branch" in str(ex):   # inside a BxxF long-branch macro
                if idx in pad:
                    raise
                pad.add(idx)
                continue
            if idx in long or not BR_RE.match(lines[idx]):
                raise
            long.add(idx)


def compile_and_assemble(src, fname="<input>", out_path=None):
    lib_dir = ROOT / "lib"
    inc = None
    base = None
    if out_path:
        base = Path(out_path).resolve().parent
        inc = os.path.relpath(lib_dir / "stdlib.asm", base)
    lines, info = compile_program(src, fname, lib_dir, inc)
    mem, labels, listing, text, nlong, warns = assemble_relaxed(lines, base or lib_dir)
    info.update(mem=mem, labels=labels, text=text, long_branches=nlong, warnings=warns, listing=listing)
    return info


# ---------------------------------------------------------------------
# running on the emulator
# ---------------------------------------------------------------------
class Ports:
    def __init__(self, inputs=None):
        self.inputs = dict(inputs or {})
        self.writes = []

    def rd(self, k):
        v = self.inputs.get(k, 0)
        if isinstance(v, (list, tuple)):
            if not v:
                return 0
            x = v[0]
            self.inputs[k] = list(v[1:]) or [x] if len(v) > 1 else v
            return x & 0xFF
        return v & 0xFF

    def wr(self, k, v):
        self.writes.append((k, v))


def run_image(mem, inputs=None, max_steps=2_000_000):
    import isaac_newtoast as d
    ports = Ports(inputs)
    cpu = d.CPU()
    cpu.load(mem)
    cpu.port_read, cpu.port_write = ports.rd, ports.wr
    timeout = False
    try:
        cpu.run(max_steps)
    except RuntimeError:
        timeout = True
    return cpu, ports, timeout


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description="NTF Fortran-subset compiler for Isaac Newtoast")
    ap.add_argument("src")
    ap.add_argument("-o", "--output")
    ap.add_argument("--run", action="store_true", help="assemble and run on the emulator")
    ap.add_argument("--max-steps", type=lambda x: int(x, 0), default=2_000_000)
    ap.add_argument("--in", dest="inputs", default="", help="port inputs, e.g. 5=1,5=2 (read in order)")
    ap.add_argument("--stats", action="store_true")
    a = ap.parse_args(argv)
    src = Path(a.src).read_text(encoding="utf-8")
    try:
        info = compile_and_assemble(src, a.src, a.output)
    except NtfError as e:
        print(e.fmt(a.src), file=sys.stderr)
        return 1
    except Exception as e:      # assembler errors
        if e.__class__.__name__ == "AsmError":
            print(f"{a.src}: internal assembler error: {e}", file=sys.stderr)
            return 2
        raise
    if a.output:
        Path(a.output).parent.mkdir(parents=True, exist_ok=True)
        Path(a.output).write_text(info["text"])
    code = [x for x in info["mem"] if x < 0x8000]
    size = (max(code) + 1) if code else 0
    if a.stats or not a.run:
        print(f"{a.src}: ROM image {size} bytes, relaxed branches {info['long_branches']}, "
              f"peephole removed {info['peephole_removed']}, runtime {info['runtime']}", file=sys.stderr)
    if a.run:
        inputs = {}
        for part in filter(None, a.inputs.split(",")):
            k, v = part.split("=")
            inputs.setdefault(int(k, 0), []).append(int(v, 0))
        cpu, ports, timeout = run_image(info["mem"], inputs, a.max_steps)
        for k, v in ports.writes:
            print(f"port 0x{k:02X} <- {v} (0x{v:02X})")
        state = "STEP LIMIT" if timeout else ("halted" if cpu.halted else "stopped")
        print(f"{state} pc=0x{cpu.pc:04X} instructions={cpu.steps} clock_steps={cpu.cycles}")
        return 3 if timeout else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
