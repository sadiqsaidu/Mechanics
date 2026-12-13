# Truss Studio, desktop edition: the web app in web/ rebuilt with tkinter.
# Like the web page, it does no engineering itself: web/bridge.py parses and
# solves the input with structure.py, and this file only draws and interacts.
#
#   python3 studio.py
import json
import math
import os
import sys
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "web")]
import bridge  # noqa: E402  (needs the path above)

EXAMPLES = [
    ("Example", "truss.txt"), ("Warren bridge", "warren.txt"), ("Baltimore", "baltimore.txt"),
    ("Howe roof", "howe_roof.txt"), ("Cantilever", "cantilever.txt"),
]
CUSTOM = len(EXAMPLES)  # the last tab holds the user's own structure, saved to a file
CUSTOM_FILE = Path.home() / ".truss_studio_custom.txt"
CUSTOM_TEMPLATE = """# Your structure. It solves as you type
# and is saved on this computer.
#
# nodes: id: (x, y) (supports)
#   supports: xy = pin, x or y = roller,
#   () = free
# loads: node -> (Fx, Fy)
# bars:  id: (start -> end) area E
# Keep units consistent. The examples
# use cm, N and N/cm2.

nodes
1: (0.0, 0.0) (xy)
2: (300.0, 0.0) (y)
3: (150.0, 200.0) ()

loads
3 -> (0.0, -1000.0)

bars
1: (1 -> 2) 10 20000000
2: (1 -> 3) 10 20000000
3: (2 -> 3) 10 20000000
"""

# The web page's light palette
BG, INK, MUTE, PLANE = "#ffffff", "#111111", "#6b6b66", "#f0f0ed"
RULE, GRID, TEN, COM = "#d8d8d4", "#efefec", "#1d5fae", "#d2361f"
SEL, SELROW, ERR, ERRLINE = "#ffe600", "#fff27a", "#b3261e", "#fde7e5"


def num(v, d=1):
    """Format like the page: thousands separators, fixed decimals, no -0."""
    v = 0 if abs(v) < 1e-12 else v
    s = f"{v:,.{d}f}"
    return s[1:] if s.startswith("-") and float(s.replace(",", "")) == 0 else s


def blend(color, amount, base=BG):
    """`amount` of `color` mixed over `base`: stands in for SVG opacity."""
    c = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(base[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(b[i] + (c[i] - b[i]) * amount):02x}" for i in range(3))


def pick_font(*names):
    available = set(tkfont.families())
    return next((n for n in names if n in available), names[-1])


def seg_dist(px, py, a, b):
    """Distance from point (px, py) to segment a-b, all on screen."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = 0 if dx == dy == 0 else max(0, min(1, ((px - a[0]) * dx + (py - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - a[0] - t * dx, py - a[1] - t * dy)


# ---------------------------------------------------------------- widgets


class Slider(tk.Canvas):
    """A thin-track slider like the page's range input."""

    def __init__(self, parent, lo, hi, value, command, width=150):
        super().__init__(parent, width=width, height=28, bg=BG, highlightthickness=0, cursor="hand2")
        self.lo, self.hi, self.value, self.command, self.w = lo, hi, value, command, width
        self.bind("<Button-1>", self.drag)
        self.bind("<B1-Motion>", self.drag)
        self.draw()

    def drag(self, e):
        p = max(0, min(1, (e.x - 8) / (self.w - 16)))
        self.value = round((self.lo + p * (self.hi - self.lo)) / 0.05) * 0.05
        self.draw()
        self.command(self.value)

    def draw(self):
        self.delete("all")
        x = 8 + (self.value - self.lo) / (self.hi - self.lo) * (self.w - 16)
        self.create_line(0, 14, self.w, 14, fill=INK, width=2)
        self.create_oval(x - 7, 7, x + 7, 21, fill=BG, outline=INK, width=2)


class Table(tk.Frame):
    """A scrolling table drawn on a canvas, so cells can hold the stress bars."""

    ROW, HEAD = 32, 34

    def __init__(self, parent, columns, on_click=None, fonts=None):
        super().__init__(parent, bg=BG)
        self.columns, self.on_click, self.f = columns, on_click, fonts
        self.rows, self.selected, self.hover = [], None, None
        width = sum(c[1] for c in columns)
        tk.Frame(self, bg=INK, height=1).pack(fill="x", pady=(12, 0))
        self.head = tk.Canvas(self, height=self.HEAD, width=width, bg=BG, highlightthickness=0)
        self.head.pack(fill="x")
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True)
        self.body = tk.Canvas(body, width=width, bg=BG, highlightthickness=0)
        bar = tk.Scrollbar(body, orient="vertical", command=self.body.yview)
        self.body.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.body.pack(side="left", fill="both", expand=True)
        self.body.bind("<Button-1>", self.click)
        self.body.bind("<Motion>", self.motion)
        self.body.bind("<Leave>", lambda e: self.motion(None))
        for w in (self.body, self.head):
            w.bind("<Configure>", lambda e: self.draw())
            w.bind("<MouseWheel>", lambda e: self.body.yview_scroll(-1 if e.delta > 0 else 1, "units"))
            w.bind("<Button-4>", lambda e: self.body.yview_scroll(-1, "units"))
            w.bind("<Button-5>", lambda e: self.body.yview_scroll(1, "units"))

    def set_rows(self, rows, selected=None):
        self.rows, self.selected = rows, selected
        self.draw()

    def row_at(self, y):
        i = int(self.body.canvasy(y) // self.ROW)
        return i if 0 <= i < len(self.rows) else None

    def click(self, e):
        i = self.row_at(e.y)
        if i is not None and self.on_click:
            self.on_click(self.rows[i]["key"])

    def motion(self, e):
        i = None if e is None else self.row_at(e.y)
        if i != self.hover:
            self.hover = i
            self.draw()
        self.body.configure(cursor="hand2" if i is not None and self.on_click else "")

    def cells(self, canvas, y, values, font, color):
        x, W = 0, canvas.winfo_width()
        for (title, width, align), value in zip(self.columns, values):
            if align == "bar":
                if value:
                    frac, positive = value
                    mid, half = x + width / 2, (width - 14) / 2
                    canvas.create_line(mid, y - 8, mid, y + 8, fill=MUTE)
                    end = mid + frac * half if positive else mid - frac * half
                    if frac:
                        canvas.create_rectangle(min(mid, end), y - 5, max(mid, end), y + 5,
                                                fill=TEN if positive else COM, width=0)
            elif align == "w":
                canvas.create_text(x, y, text=value, anchor="w", font=font, fill=color)
            else:
                canvas.create_text(x + width - 8, y, text=value, anchor="e", font=font, fill=color)
            x += width
        return W

    def draw(self):
        self.head.delete("all")
        W = self.cells(self.head, self.HEAD / 2, [c[0] for c in self.columns], self.f["th"], MUTE)
        self.head.create_line(0, self.HEAD - 1, W, self.HEAD - 1, fill=RULE)
        c = self.body
        c.delete("all")
        for i, row in enumerate(self.rows):
            y0 = i * self.ROW
            bg = SELROW if row["key"] == self.selected and self.selected is not None else (
                PLANE if i == self.hover and self.on_click else None)
            if bg:
                c.create_rectangle(0, y0, W, y0 + self.ROW, fill=bg, width=0)
            self.cells(c, y0 + self.ROW / 2, row["cells"], self.f["td"], INK)
            c.create_line(0, y0 + self.ROW - 1, W, y0 + self.ROW - 1, fill=RULE)
        c.configure(scrollregion=(0, 0, W, len(self.rows) * self.ROW))

    def show(self, key):
        """Scroll so the row with `key` is visible."""
        for i, row in enumerate(self.rows):
            if row["key"] == key:
                top, bottom = self.body.yview()
                total = max(len(self.rows) * self.ROW, 1)
                y0, y1 = i * self.ROW / total, (i + 1) * self.ROW / total
                if y0 < top or y1 > bottom:
                    self.body.yview_moveto(max(0, y0 - (bottom - top) / 2))
                return


# ---------------------------------------------------------------- the app


class Studio:
    def __init__(self, root):
        self.root = root
        self.examples = [(HERE / "examples" / f).read_text(encoding="utf-8") for _, f in EXAMPLES]
        self.example, self.model, self.sel = 0, None, None
        self.mul, self.anim, self.view, self.drag, self.f_disp = 1.0, 1.0, None, None, 0.0
        self.pending_move = self.debounce = self.armed = None
        self.quiet = False  # set while the program, not the user, changes the text

        sans = pick_font("Hanken Grotesk", "Inter", "Segoe UI", "SF Pro Text", "Helvetica Neue",
                         "DejaVu Sans", "Helvetica")
        mono = pick_font("IBM Plex Mono", "JetBrains Mono", "Consolas", "Menlo", "DejaVu Sans Mono",
                         "Courier")
        self.f = {
            "h1": (sans, -40, "bold"), "h2": (sans, -18, "bold"), "sub": (sans, -16),
            "btn": (sans, -14), "ui": (sans, -14), "small": (sans, -13),
            "kpi": (sans, -24, "bold"), "svg": tkfont.Font(family=sans, size=-13),
            "svgb": tkfont.Font(family=sans, size=-13, weight="bold"),
            "mono": (mono, -14), "th": (sans, -14), "td": (sans, -14),
        }
        root.title("Truss Studio")
        root.configure(bg=BG)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{min(1360, sw - 60)}x{min(1000, sh - 80)}")
        root.minsize(980, 640)
        self.build()
        self.load(0)

    # ---------- layout

    def build(self):
        f, root = self.f, self.root
        header = tk.Frame(root, bg=BG, padx=40, pady=22)
        header.pack(fill="x")
        left = tk.Frame(header, bg=BG)
        left.pack(side="left", anchor="s")
        tk.Label(left, text="Truss Studio", font=f["h1"], bg=BG, fg=INK).pack(anchor="w")
        tk.Label(left, bg=BG, fg=MUTE, font=f["sub"],
                 text="Edit the structure, drag its nodes, read the forces. "
                      "Solved by the project's Python code.", wraplength=460, justify="left",
                 ).pack(anchor="w", pady=(6, 0))
        presets = tk.Frame(header, bg=INK, padx=1, pady=1)
        presets.pack(side="right", anchor="s")
        self.tabs = []
        for i, (name, *_) in enumerate(EXAMPLES + [("Your structure",)]):
            b = tk.Label(presets, text=name, font=f["btn"], bg=BG, fg=INK, padx=16, pady=11, cursor="hand2")
            b.grid(row=0, column=i, padx=(1 if i else 0, 0))
            b.bind("<Button-1>", lambda e, i=i: self.load(i))
            b.bind("<Enter>", lambda e, i=i: self.tab_hover(i, True))
            b.bind("<Leave>", lambda e, i=i: self.tab_hover(i, False))
            self.tabs.append(b)
        tk.Frame(root, bg=RULE, height=1).pack(fill="x")

        panes = tk.PanedWindow(root, orient="vertical", bg=RULE, sashwidth=5, bd=0, showhandle=False)
        panes.pack(fill="both", expand=True)
        work = tk.Frame(panes, bg=BG, padx=40)
        results = tk.Frame(panes, bg=BG, padx=40, pady=24)
        panes.add(work, minsize=420, stretch="always")
        panes.add(results, minsize=180, height=250, stretch="never")

        # Stage: tools above the drawing
        stage = tk.Frame(work, bg=BG, pady=18)
        stage.pack(side="left", fill="both", expand=True)
        tk.Frame(work, bg=RULE, width=1).pack(side="left", fill="y", padx=(24, 0))
        tools = tk.Frame(stage, bg=BG)
        tools.pack(fill="x", pady=(0, 12))
        tk.Label(tools, text="Deformation", font=f["ui"], bg=BG, fg=INK).pack(side="left")
        Slider(tools, 0, 3, 1, self.set_mul).pack(side="left", padx=10)
        self.defv = tk.Label(tools, text="", font=f["ui"], bg=BG, fg=INK, width=8, anchor="w")
        self.defv.pack(side="left")
        self.orig, self.ids = tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        for text, var in (("Original shape", self.orig), ("Labels", self.ids)):
            tk.Checkbutton(tools, text=text, variable=var, command=self.draw, font=f["ui"], bg=BG, fg=INK,
                           activebackground=BG, highlightthickness=0, bd=0, cursor="hand2",
                           selectcolor=BG).pack(side="left", padx=(12, 12))
        legend = tk.Frame(tools, bg=BG)
        legend.pack(side="right")
        for col, text in ((0, "Compression"), (2, "Tension")):
            tk.Label(legend, text=text, font=f["small"], bg=BG, fg=MUTE).grid(row=0, column=col, padx=4)
        ramp = tk.Canvas(legend, width=120, height=8, highlightthickness=0, bg=BG)
        ramp.grid(row=0, column=1)
        for x in range(120):
            p = x / 119  # com, fading to near white at 48%, ten from 52%
            color = (blend(COM, 1 - 0.85 * p / 0.48) if p <= 0.48 else
                     blend(TEN, 0.15 + 0.85 * (p - 0.52) / 0.48) if p >= 0.52 else
                     blend(COM, 0.15) if p < 0.5 else blend(TEN, 0.15))
            ramp.create_line(x, 0, x, 8, fill=color)
        self.lmin = tk.Label(legend, font=f["small"], bg=BG, fg=MUTE)
        self.lmax = tk.Label(legend, font=f["small"], bg=BG, fg=MUTE)
        self.lmin.grid(row=1, column=0, padx=4)
        self.lmax.grid(row=1, column=2, padx=4)

        self.canvas = tk.Canvas(stage, bg=BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.canvas.bind("<Button-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<Motion>", self.hover)

        # Side: the input file and key figures
        side = tk.Frame(work, bg=BG, width=380, padx=24, pady=18)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        head = tk.Frame(side, bg=BG)
        head.pack(fill="x")
        tk.Label(head, text="Input file", font=f["h2"], bg=BG, fg=INK).pack(side="left")
        self.reset = tk.Label(head, text="Reset example", font=(f["btn"][0], -14, "underline"),
                              bg=BG, fg=MUTE, cursor="hand2")
        self.reset.pack(side="right")
        self.reset.bind("<Button-1>", lambda e: self.reset_clicked())
        box = tk.Frame(side, bg=PLANE, highlightthickness=1, highlightbackground=RULE, highlightcolor=INK)
        self.src = tk.Text(box, font=f["mono"], bg=PLANE, fg=INK, insertbackground=INK, relief="flat", bd=0,
                           wrap="none", undo=True, padx=14, pady=12, spacing1=2, spacing3=2,
                           highlightthickness=0, selectbackground=SELROW, selectforeground=INK, height=14)
        yscroll = tk.Scrollbar(box, orient="vertical", command=self.src.yview)
        self.src.configure(yscrollcommand=yscroll.set)
        yscroll.pack(side="right", fill="y")
        self.src.pack(fill="both", expand=True)
        self.src.tag_configure("err", background=ERRLINE)
        self.src.bind("<<Modified>>", self.edited)
        self.src.bind("<FocusIn>", lambda e: box.configure(highlightbackground=INK))
        self.src.bind("<FocusOut>", lambda e: box.configure(highlightbackground=RULE))
        self.status = tk.Label(side, text="", font=f["ui"], bg=BG, fg=MUTE, anchor="w", justify="left",
                               wraplength=330)
        exports = tk.Frame(side, bg=BG)
        exports.pack(side="bottom", fill="x", pady=(14, 0))
        kpis = tk.Frame(side, bg=BG)
        kpis.pack(side="bottom", fill="x")
        tk.Frame(side, bg=RULE, height=1).pack(side="bottom", fill="x")
        self.status.pack(side="bottom", fill="x", pady=(8, 8))
        box.pack(fill="both", expand=True, pady=(12, 0))
        kpis.columnconfigure((0, 2), weight=1, uniform="k")
        self.kpi = []
        for i in range(4):
            r, c = divmod(i, 2)
            cell = tk.Frame(kpis, bg=BG, pady=10)
            cell.grid(row=2 * r, column=2 * c, sticky="nsew", padx=(0, 12) if c == 0 else (14, 0))
            labels = [tk.Label(cell, font=f["small"], bg=BG, fg=MUTE, anchor="w")]
            value = tk.Frame(cell, bg=BG)
            labels += [tk.Label(value, font=f["kpi"], bg=BG, fg=INK), tk.Label(value, font=f["small"], bg=BG, fg=MUTE)]
            labels.append(tk.Label(cell, font=f["small"], bg=BG, fg=MUTE, anchor="w", justify="left",
                                   wraplength=150))
            labels[0].pack(fill="x")
            value.pack(fill="x")
            labels[1].pack(side="left")
            labels[2].pack(side="left", anchor="s", pady=(0, 4), padx=(4, 0))
            labels[3].pack(fill="x")
            self.kpi.append(labels)
            tk.Frame(kpis, bg=RULE, height=1).grid(row=2 * r + 1, column=0, columnspan=3, sticky="ew")
        tk.Frame(kpis, bg=RULE, width=1).grid(row=0, column=1, rowspan=4, sticky="ns")

        same = tk.Frame(exports, bg=BG)
        same.pack(side="top", anchor="w", pady=(0, 6))
        tk.Label(same, text="Same files as ", font=f["small"], bg=BG, fg=MUTE).pack(side="left")
        tk.Label(same, text="truss.py", font=(f["mono"][0], -13), bg=BG, fg=MUTE).pack(side="left")
        self.dl = []
        for name in ("result.svg", "result.txt"):
            b = tk.Label(exports, text=name, font=f["btn"], bg=BG, fg=INK, padx=12, pady=8, cursor="hand2",
                         highlightthickness=1, highlightbackground=INK)
            b.pack(side="right", padx=(8, 0))
            b.bind("<Button-1>", lambda e, n=name: self.save(n))
            b.bind("<Enter>", lambda e, b=b: b.configure(bg=PLANE) if b["fg"] == INK else None)
            b.bind("<Leave>", lambda e, b=b: b.configure(bg=BG))
            self.dl.append(b)

        # Results: bars and nodes tables
        bars = tk.Frame(results, bg=BG)
        bars.pack(side="left", fill="both", expand=True)
        tk.Frame(results, bg=BG, width=40).pack(side="left")
        nodes = tk.Frame(results, bg=BG)
        nodes.pack(side="left", fill="both", expand=True)
        tk.Label(bars, text="Bars", font=f["h2"], bg=BG, fg=INK).pack(anchor="w")
        self.tbars = Table(bars, [("Bar", 60, "w"), ("Nodes", 80, "e"), ("Length", 90, "e"), ("Δl", 90, "e"),
                                  ("Stress σ", 100, "e"), ("", 150, "bar"), ("Force", 100, "e")],
                           on_click=self.select, fonts=f)
        self.tbars.pack(fill="both", expand=True)
        tk.Label(nodes, text="Nodes", font=f["h2"], bg=BG, fg=INK).pack(anchor="w")
        tk.Label(nodes, text="Units follow the input. The examples use the book's units: cm, N and N/cm².",
                 font=f["small"], bg=BG, fg=MUTE, anchor="w").pack(side="bottom", fill="x", pady=(14, 0))
        self.tnodes = Table(nodes, [("Node", 60, "w"), ("uₓ", 90, "e"), ("uᵧ", 90, "e"), ("Rₓ", 100, "e"),
                                    ("Rᵧ", 100, "e")], fonts=f)
        self.tnodes.pack(fill="both", expand=True)

    def tab_hover(self, i, inside):
        if i != self.example:
            self.tabs[i].configure(bg=PLANE if inside else BG)

    # ---------- solving: text -> model with node/bar dicts linked together

    def text(self):
        return self.src.get("1.0", "end-1c")

    def set_text(self, text):
        self.quiet = True
        self.src.delete("1.0", "end")
        self.src.insert("1.0", text)
        self.src.edit_modified(False)
        self.quiet = False

    def run(self):
        self.src.tag_remove("err", "1.0", "end")
        out = json.loads(bridge.solve(self.text()))
        if "error" in out:
            line = out.get("line")
            self.status.configure(fg=ERR, text=(f"Line {line}: " if line else "") + out["error"])
            if line:
                self.src.tag_add("err", f"{line}.0", f"{line}.0 lineend+1c")
            self.enable_exports(False)
            return
        nodes = {n["id"]: n for n in out["nodes"]}
        for b in out["bars"]:
            b["a"], b["b"] = nodes[b["a"]], nodes[b["b"]]
        self.model = out
        if not any(b["id"] == self.sel for b in out["bars"]):
            self.sel = max(out["bars"], key=lambda b: abs(b["stress"]))["id"] if out["bars"] else None
        n_nodes, n_bars = len(out["nodes"]), len(out["bars"])
        self.status.configure(fg=MUTE, text=f"Solved {n_nodes} nodes and {n_bars} bars")
        self.enable_exports(True)
        self.draw()
        self.tables()
        self.kpis()

    def enable_exports(self, on):
        for b in self.dl:
            b.configure(fg=INK if on else RULE, highlightbackground=INK if on else RULE,
                        cursor="hand2" if on else "")

    # ---------- drawing

    def fit(self, W, H, nodes):
        # Model -> screen: scale k and origin (ox, oy); screen y points down
        xs, ys = [n["x"] for n in nodes], [n["y"] for n in nodes]
        pad, top = (48 if W < 520 else 90), (0 if W < 600 else 30)
        # Leave room for the bar inspector: below the drawing, or beside it on short windows
        bottom = 230 if H >= 600 else 0
        left = 0 if bottom else 250
        W -= left
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        k = min((W - 2 * pad) / max(x1 - x0, 1), max(H - top - bottom - 160, 60) / max(y1 - y0, 1))
        return {"k": k, "ox": left + (W - (x1 - x0) * k) / 2 - x0 * k,
                "oy": top + (H - top - bottom + (y1 - y0) * k) / 2 + y0 * k, "size": max(x1 - x0, y1 - y0)}

    def P(self, n, d=None):
        d = self.f_disp if d is None else d
        v = self.view
        return (v["ox"] + (n["x"] + d * n["ux"]) * v["k"], v["oy"] - (n["y"] + d * n["uy"]) * v["k"])

    def label(self, x, y, text, anchor="sw", fill=INK, font=None):
        """Text with a background-coloured halo, like the page's paint-order stroke."""
        font = font or self.f["svg"]
        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, 1), (-1, 1), (1, -1)):
            self.canvas.create_text(x + dx, y + dy, text=text, anchor=anchor, fill=BG, font=font)
        self.canvas.create_text(x, y, text=text, anchor=anchor, fill=fill, font=font)

    def draw(self):
        m, c = self.model, self.canvas
        if not m:
            return
        c.delete("all")
        W, H = c.winfo_width(), c.winfo_height()
        if W < 10 or H < 10:
            return
        if not self.drag:
            self.view = self.fit(W, H, m["nodes"])
        k, ox, oy, size = self.view["k"], self.view["ox"], self.view["oy"], self.view["size"]
        # Displacements are tiny, so exaggerate them to about 6% of the structure's size
        umax = max([math.hypot(n["ux"], n["uy"]) for n in m["nodes"]] + [1e-12])
        auto = size * 0.06 / umax
        self.f_disp = auto * self.mul * self.anim
        self.defv.configure(text="×" + num(auto * self.mul, 0))
        smax = max([abs(b["stress"]) for b in m["bars"]] + [1e-12])
        amax = max([b["A"] for b in m["bars"]] + [1e-12])
        self.lmin.configure(text=num(-smax, 0))
        self.lmax.configure(text=num(smax, 0))

        step = next((s for s in (10, 20, 50, 100, 200, 500, 1000, 2000) if s * k >= 36), 5000)
        x = math.ceil(-ox / k / step) * step
        while ox + x * k < W:
            c.create_line(ox + x * k, 0, ox + x * k, H, fill=GRID)
            x += step
        y = math.floor(oy / k / step) * step
        while oy - y * k < H:
            c.create_line(0, oy - y * k, W, oy - y * k, fill=GRID)
            y -= step

        if self.orig.get():
            for b in m["bars"]:
                c.create_line(*self.P(b["a"], 0), *self.P(b["b"], 0), fill=MUTE, dash=(4, 4))
        sel = next((b for b in m["bars"] if b["id"] == self.sel), None)
        if sel:
            c.create_line(*self.P(sel["a"]), *self.P(sel["b"]), fill=SEL, width=16, capstyle="round")
        for b in m["bars"]:
            w = 1.6 + 4.4 * math.sqrt(b["A"] / amax)
            o = 0.3 + 0.7 * abs(b["stress"]) / smax
            c.create_line(*self.P(b["a"]), *self.P(b["b"]), width=w, capstyle="round",
                          fill=blend(TEN if b["stress"] >= 0 else COM, o, SEL if b is sel else BG))
        for n in m["nodes"]:
            if n["cx"] or n["cy"]:
                self.support(n, self.P(n))
        # Busy structures get shorter, unlabelled load arrows and no node numbers
        loaded = [n for n in m["nodes"] if n["fx"] or n["fy"]]
        busy = len(loaded) > 12
        for n in loaded:
            text = "" if busy else num(math.hypot(n["fx"], n["fy"]), 0) + " N"
            self.arrow(self.P(n), n["fx"], n["fy"], text, 32 if busy else 56)

        labels = self.ids.get()
        ids = labels and len(m["nodes"]) <= 25
        for n in m["nodes"]:
            x, y = self.P(n)
            r = 7 if self.drag is n else 5
            c.create_oval(x - r, y - r, x + r, y + r, fill=BG, outline=INK, width=2)
            if ids:
                self.label(x + 8, y - 4, str(n["id"]))
            if labels and (n["cx"] or n["cy"]):
                parts = ([f"Rx {num(n['rx'], 0)}"] if n["cx"] else []) + ([f"Ry {num(n['ry'], 0)}"] if n["cy"] else [])
                self.label(min(max(x, 64), W - 64), y + 52, "  ".join(parts), anchor="s", fill=MUTE)
        if sel:
            (ax, ay), (bx, by) = self.P(sel["a"]), self.P(sel["b"])
            self.label((ax + bx) / 2, (ay + by) / 2 - 8, f"σ {num(sel['stress'], 1)}", anchor="s",
                       font=self.f["svgb"])
        c.create_text(0, 8, text="Drag a node to move it. Click a bar to inspect it.", anchor="nw",
                      fill=MUTE, font=self.f["svg"])
        self.inspect(sel, H)

    def support(self, n, at):
        # Pinned (x and y fixed): triangle on hatched ground. Roller (one direction): triangle on wheels.
        c, (x0, y0) = self.canvas, at
        turn = n["cx"] and not n["cy"]
        roller = not (n["cx"] and n["cy"])
        base = 30 if roller else 18

        def T(px, py):  # rotate 90° for supports that only hold x
            return (x0 - py, y0 + px) if turn else (x0 + px, y0 + py)

        c.create_polygon(*T(0, 0), *T(-11, 18), *T(11, 18), fill=BG, outline=INK, width=1.5)
        if roller:
            for cx in (-6, 6):
                px, py = T(cx, 23.5)
                c.create_oval(px - 4.5, py - 4.5, px + 4.5, py + 4.5, outline=INK, width=1.5)
        c.create_line(*T(-18, base), *T(18, base), fill=INK, width=1.5)
        for i in range(-16, 17, 6):
            c.create_line(*T(i, base), *T(i - 6, base + 7), fill=INK, width=1)

    def arrow(self, at, fx, fy, text, length):
        x, y = at
        L = math.hypot(fx, fy)
        ux, uy, gap = fx / L, -fy / L, 7
        tx, ty = x - ux * (length + gap), y - uy * (length + gap)
        hx, hy = x - ux * gap, y - uy * gap
        px, py, bx, by = -uy * 5, ux * 5, hx - ux * 11, hy - uy * 11
        self.canvas.create_line(tx, ty, bx, by, fill=INK, width=2)
        self.canvas.create_polygon(hx, hy, bx + px, by + py, bx - px, by - py, fill=INK)
        if text:
            self.label(tx - ux * 6, ty - uy * 6 + (-2 if uy < 0 else 12), text, anchor="s")

    def inspect(self, b, H):
        """The selected bar's figures, in a box at the bottom left of the drawing."""
        if not b:
            return
        rows = [
            ("State", "Tension" if b["stress"] >= 0 else "Compression"), ("Length", num(b["length"], 1) + " cm"),
            ("Elongation", num(b["elongation"], 4) + " cm"), ("Strain", f"{b['strain']:.3e}"),
            ("Stress", num(b["stress"], 2) + " N/cm²"), ("Axial force", num(b["force"], 0) + " N"),
            ("Area, E", f"{num(b['A'], 1)} cm², {b['E']:.1e}"),
        ]
        c, font, bold = self.canvas, self.f["svg"], self.f["svgb"]
        title = f"Bar {b['id']}, node {b['a']['id']} to {b['b']['id']}"
        kw = max(font.measure(k) for k, _ in rows)
        vw = max(font.measure(v) for _, v in rows)
        w = max(230, 28 + kw + 18 + vw, 28 + bold.measure(title))
        line = font.metrics("linespace") + 3
        h = 12 + line + 6 + len(rows) * line + 10
        x0, y0 = 0, H - h - 5
        c.create_rectangle(x0 + 4, y0 + 4, x0 + w + 4, y0 + h + 4, fill=SEL, width=0)
        c.create_rectangle(x0, y0, x0 + w, y0 + h, fill=BG, outline=INK)
        c.create_text(x0 + 14, y0 + 12, text=title, anchor="nw", font=bold, fill=INK)
        for i, (key, value) in enumerate(rows):
            y = y0 + 12 + line + 6 + i * line
            c.create_text(x0 + 14, y, text=key, anchor="nw", font=font, fill=MUTE)
            c.create_text(x0 + w - 14, y, text=value, anchor="ne", font=font, fill=INK)

    # ---------- tables and key figures

    def tables(self):
        m = self.model
        smax = max([abs(b["stress"]) for b in m["bars"]] + [1e-12])
        self.tbars.set_rows([{
            "key": b["id"],
            "cells": [str(b["id"]), f"{b['a']['id']}–{b['b']['id']}", num(b["length"], 1),
                      num(b["elongation"], 4), num(b["stress"], 1),
                      (abs(b["stress"]) / smax, b["stress"] >= 0), num(b["force"], 0)],
        } for b in m["bars"]], self.sel)
        self.tnodes.set_rows([{
            "key": n["id"],
            "cells": [str(n["id"]), num(n["ux"], 4), num(n["uy"], 4),
                      num(n["rx"], 1) if n["cx"] else "–", num(n["ry"], 1) if n["cy"] else "–"],
        } for n in m["nodes"]])

    def kpis(self):
        m = self.model
        t = max(m["bars"], key=lambda b: b["stress"], default=None)
        t = t if t and t["stress"] > 0 else None
        c = min(m["bars"], key=lambda b: b["stress"], default=None)
        c = c if c and c["stress"] < 0 else None
        d = max(m["nodes"], key=lambda n: math.hypot(n["ux"], n["uy"]))
        # Loads plus reactions should add up to zero
        gap = math.hypot(sum(n["fx"] + n["rx"] for n in m["nodes"]), sum(n["fy"] + n["ry"] for n in m["nodes"]))
        items = [
            ("Peak tension", num(t["stress"] if t else 0, 0), "N/cm²", f"bar {t['id']}" if t else "none"),
            ("Peak compression", num(c["stress"] if c else 0, 0), "N/cm²", f"bar {c['id']}" if c else "none"),
            ("Largest displacement", num(math.hypot(d["ux"], d["uy"]), 3), "cm", f"node {d['id']}"),
            ("Equilibrium gap", "0" if gap < 1e-6 else num(gap, 2), "N", "reactions use deformed geometry"),
        ]
        for labels, values in zip(self.kpi, items):
            for label, value in zip(labels, values):
                label.configure(text=value)

    # ---------- dragging a node rewrites its line in the input file

    def hit(self, x, y):
        if not self.model:
            return None, None
        for n in self.model["nodes"]:
            px, py = self.P(n)
            if math.hypot(px - x, py - y) <= 9:
                return "node", n
        best = min(self.model["bars"], key=lambda b: seg_dist(x, y, self.P(b["a"]), self.P(b["b"])), default=None)
        if best and seg_dist(x, y, self.P(best["a"]), self.P(best["b"])) <= 8:
            return "bar", best
        return None, None

    def hover(self, e):
        kind, _ = self.hit(e.x, e.y)
        self.canvas.configure(cursor="fleur" if kind == "node" else "hand2" if kind == "bar" else "")

    def press(self, e):
        kind, item = self.hit(e.x, e.y)
        if kind == "bar":
            self.select(item["id"])
            self.tbars.show(item["id"])
        elif kind == "node":
            self.drag = item
            self.draw()

    def motion(self, e):
        # Re-solve at most once per idle moment while dragging
        if not self.drag:
            return
        if not self.pending_move:
            self.root.after_idle(self.flush_move)
        self.pending_move = (e.x, e.y)

    def flush_move(self):
        if self.pending_move and self.drag:
            self.move_node(self.drag, *self.pending_move)
        self.pending_move = None

    def release(self, e):
        self.flush_move()
        if self.drag:
            self.drag = None
            self.draw()

    def move_node(self, n, sx, sy):
        k, ox, oy = self.view["k"], self.view["ox"], self.view["oy"]
        x = round((sx - ox) / k / 10) * 10
        y = round((oy - sy) / k / 10) * 10
        lines = self.text().split("\n")
        i = node_line(lines, n["id"])
        if i < 0:
            return
        lines[i] = f"{n['id']}: ({x:.1f}, {y:.1f}) ({'x' if n['cx'] else ''}{'y' if n['cy'] else ''})"
        view = self.src.yview()[0]
        self.set_text("\n".join(lines))
        self.src.yview_moveto(view)
        if self.example == CUSTOM:
            save_custom(self.text())
        self.run()
        # The solver made new node dicts: keep dragging the one with the same id
        if self.model:
            self.drag = next((m for m in self.model["nodes"] if m["id"] == n["id"]), None)

    # ---------- other controls

    def select(self, bar_id):
        self.sel = bar_id
        self.draw()
        self.tables()

    def set_mul(self, value):
        self.mul = value
        self.draw()

    def edited(self, _):
        if not self.src.edit_modified():
            return
        self.src.edit_modified(False)
        if self.quiet:
            return
        if self.example == CUSTOM:
            save_custom(self.text())
        if self.debounce:
            self.root.after_cancel(self.debounce)
        self.debounce = self.root.after(150, self.run)

    def reset_clicked(self):
        # On the custom tab, clearing needs a second click so work isn't lost by accident
        if self.example == CUSTOM and not self.armed:
            self.reset.configure(text="Click again to clear")
            self.armed = self.root.after(3000, self.disarm)
            return
        self.disarm()
        if self.example == CUSTOM:
            save_custom(CUSTOM_TEMPLATE)
        self.load(self.example)

    def disarm(self):
        if self.armed:
            self.root.after_cancel(self.armed)
        self.armed = None
        self.reset.configure(text="Start over" if self.example == CUSTOM else "Reset example")

    def save(self, name):
        if self.dl[0]["fg"] != INK:
            return
        try:
            out = json.loads(bridge.export(self.text()))
        except Exception as e:  # the page disables the buttons; be safe anyway
            messagebox.showerror("Truss Studio", f"Couldn't export: {e}")
            return
        ext = name.rsplit(".", 1)[1]
        path = filedialog.asksaveasfilename(parent=self.root, initialfile=name, defaultextension="." + ext,
                                            filetypes=[(ext.upper() + " file", "*." + ext)])
        if path:
            Path(path).write_text(out[ext], encoding="utf-8")
            self.status.configure(fg=MUTE, text=f"Saved {os.path.basename(path)}")

    def load(self, i):
        self.example, self.sel = i, None
        if self.armed:
            self.root.after_cancel(self.armed)
            self.armed = None
        self.set_text(read_custom() if i == CUSTOM else self.examples[i])
        self.reset.configure(text="Start over" if i == CUSTOM else "Reset example")
        for j, tab in enumerate(self.tabs):
            tab.configure(bg=INK if j == i else BG, fg=BG if j == i else INK)
        self.anim = 0
        self.run()
        # Ease the deformation in from zero so the structure visibly "takes" the load
        start = self.root.tk.call("clock", "milliseconds")

        def tick(token=i):
            if self.example != token:
                return
            p = min(1, (self.root.tk.call("clock", "milliseconds") - start) / 700)
            self.anim = 1 - (1 - p) ** 3
            self.draw()
            if p < 1:
                self.root.after(16, tick)

        tick()


def node_line(lines, node_id):
    section = None
    for i, line in enumerate(lines):
        for name in ("nodes", "loads", "bars"):
            if line.startswith(name):
                section = name
                break
        else:
            if section == "nodes" and line.split(":")[0].strip() == str(node_id) and ":" in line:
                return i
    return -1


def read_custom():
    try:
        return CUSTOM_FILE.read_text(encoding="utf-8") or CUSTOM_TEMPLATE
    except OSError:
        return CUSTOM_TEMPLATE


def save_custom(text):
    try:
        CUSTOM_FILE.write_text(text, encoding="utf-8")
    except OSError:
        pass


if __name__ == "__main__":
    root = tk.Tk()
    Studio(root)
    root.mainloop()
