#!/usr/bin/env python3
"""Find the load-cell offsets (and scale) from a raw-count log and the weights you put on.

Input:
  - a CSV from tools/log_loadcells.py (pc_time, board_ms, raw_FL, raw_FR, raw_BL, raw_BR)
  - the weights you applied, in order, in kg. Two ways:
      whole board:  0,5,10,20,0           (each weight = total on the board)
      per cell:     0,BR:1,0,FR:1,FL:1    (CELL:kg = that weight over that one cell;
                                            0 = nothing on the board)
    Per cell, each cell is fitted only from its own loaded steps and the 0 steps.

What it does:
  1. Finds the steady stretches in the log (plateaus): the readings while a weight
     rested on the board. Readings while you were putting a weight on or taking it off
     are dropped.
  2. Matches the plateaus, in time order, to your weights.
  3. Per cell (and for the sum of all four): the mean raw count at each weight, a
     straight-line fit raw = offset + scale * kg, and the offset (the reading with no
     weight: the mean of the 0 kg plateaus, or the fit's intercept if there is none).
  4. Writes:
       <out>_filtered.csv   only the plateau rows, each with its weight
       <out>_report.html    charts: the raw log with the plateaus marked, and the
                            offset chart (mean raw minus offset against weight, per
                            cell, with the fit); plus the table
     and prints the table.

Cell -> mux channel on the board (include/build_config.h, from 2026-12-15; logs taken
before then used FL ch2, FR ch3, BL ch0, BR ch1):
  FL = ch3, FR = ch1, BL = ch2, BR = ch0 (BR counts down natively: sign -1 on the board)

Usage:
  python tools/loadcell_offsets.py run1.csv --weights 0,5,10,20,0
  python tools/loadcell_offsets.py run1.csv -w 0,BR:1,0,FR:1,FL:1,BL:1,BR:2,FR:2,0,FL:2,BL:2,0
  python tools/loadcell_offsets.py run1.csv -w 0,10,20 --min-seconds 3 --tol 3000

If it finds a different number of plateaus than weights, it lists what it found: hold
each weight longer (--min-seconds is the shortest stretch counted), or loosen / tighten
--tol (the largest spread of a cell's counts within a plateau; default per cell from its noise).

Scale note: the weights are what was on the whole board. A cell's scale is its counts
per kg of that total, so it depends on where the weight stood. For each cell's own
scale, put the weight over that cell; for one scale for the board use the "sum" row.

Only the Python standard library is used.
"""
import argparse
import csv
import datetime as dt
import html
import os
import statistics as st
import sys

CELLS = ("FL", "FR", "BL", "BR")   # F = front, B = back
CHANNEL = {"FL": 3, "FR": 1, "BL": 2, "BR": 0}   # mux channel per cell (board, 2026-12-15)
COLORS = {"FL": "#2a78d6", "FR": "#e0802a", "BL": "#2a9d5c", "BR": "#c43c5a", "sum": "#555555"}


# ---------------------------------------------------------------- input
def read_log(path):
    t, raw = [], {c: [] for c in CELLS}
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                vals = [float(r[f"raw_{c}"]) for c in CELLS]
                ts = dt.datetime.fromisoformat(r["pc_time"]).timestamp()
            except (KeyError, ValueError):
                continue   # a broken line
            t.append(ts)
            for c, v in zip(CELLS, vals):
                raw[c].append(v)
            rows.append(r)
    if len(t) < 5:
        sys.exit(f"{path}: fewer than 5 usable rows (needs pc_time and raw_FL..raw_BR columns)")
    t0 = t[0]
    return [x - t0 for x in t], raw, rows


# ---------------------------------------------------------------- plateaus
def find_plateaus(t, sigs, min_s, tols):
    """Steady stretches: windows of >= min_s seconds in which every signal in sigs stays
    within its own tolerance (tols, same order). Checking each cell on its own keeps
    1 kg over one cell apart from 1 kg over another (their sums are the same)."""
    n = len(t)
    m = len(sigs)

    def calm(i, j):
        return all(max(sigs[q][i:j + 1]) - min(sigs[q][i:j + 1]) < tols[q] for q in range(m))

    def jump(k):
        return any(abs(sigs[q][k + 1] - sigs[q][k]) >= tols[q] for q in range(m))

    def means(i, j):
        return [st.fmean(sigs[q][i:j + 1]) for q in range(m)]

    stable = [False] * n
    j = 0
    # mark every row covered by a calm window [i, j] lasting >= min_s
    for i in range(n):
        j = max(j, i)
        while j + 1 < n and t[j] - t[i] < min_s:
            j += 1
        if t[j] - t[i] < min_s * 0.8:   # not enough data left in this window
            continue
        if calm(i, j):
            for k in range(i, j + 1):
                stable[k] = True
    runs, i = [], 0
    while i < n:
        if stable[i]:
            k = i
            # a jump between two rows ends the run: the rows either side of an instant
            # weight change each belong to a calm window, but not to the same level
            while k + 1 < n and stable[k + 1] and not jump(k):
                k += 1
            if t[k] - t[i] >= min_s * 0.8:
                # drop one row at each end: it may still be part of the weight going on/off
                runs.append([i + 1, k - 1] if k - i >= 4 else [i, k])
            i = k + 1
        else:
            i += 1
    # merge neighbours at the same level on every cell, but only across a short wobble:
    # every row in the gap must stay near that level (else a weight came and went there)
    merged = []
    for r in runs:
        if merged:
            a, b = means(*merged[-1]), means(*r)
            gap = range(merged[-1][1] + 1, r[0])
            if all(abs(a[q] - b[q]) < tols[q] for q in range(m)) and all(
                    abs(sigs[q][k] - a[q]) < 2 * tols[q] for k in gap for q in range(m)):
                merged[-1][1] = r[1]
                continue
        merged.append(r)
    return merged


def fit_line(xs, ys):
    """Least squares y = a + b x. Returns a, b, r2."""
    mx, my = st.fmean(xs), st.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return my, 0.0, 0.0
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    a = my - b * mx
    ss_tot = sum((y - my) ** 2 for y in ys)
    ss_res = sum((y - (a + b * x)) ** 2 for x, y in zip(xs, ys))
    return a, b, (1.0 - ss_res / ss_tot) if ss_tot > 0 else 1.0


# ---------------------------------------------------------------- SVG charts
def svg_chart(title, series, xlabel, ylabel, bands=(), w=900, h=360, points_only=()):
    """series: [(name, color, xs, ys, dashed)]; bands: [(x0, x1, label)]."""
    xs_all = [x for _, _, xs, _, _ in series for x in xs] + [b[0] for b in bands] + [b[1] for b in bands]
    ys_all = [y for _, _, _, ys, _ in series for y in ys]
    x0, x1 = min(xs_all), max(xs_all)
    y0, y1 = min(ys_all), max(ys_all)
    if x1 == x0:
        x1 = x0 + 1
    if y1 == y0:
        y1 = y0 + 1
    pad = (y1 - y0) * 0.08
    y0, y1 = y0 - pad, y1 + pad
    L, R, T, B = 80, 20, 34, 46
    pw, ph = w - L - R, h - T - B

    def X(x):
        return L + (x - x0) / (x1 - x0) * pw

    def Y(y):
        return T + (1 - (y - y0) / (y1 - y0)) * ph

    o = [f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" xmlns="http://www.w3.org/2000/svg" '
         f'font-family="system-ui,sans-serif" font-size="12">',
         f'<text x="{L}" y="20" font-size="14" font-weight="600">{html.escape(title)}</text>']
    for bx0, bx1, lab in bands:
        o.append(f'<rect x="{X(bx0):.1f}" y="{T}" width="{max(1, X(bx1) - X(bx0)):.1f}" height="{ph}" '
                 f'fill="#f2c94c" opacity="0.18"/>')
        o.append(f'<text x="{(X(bx0) + X(bx1)) / 2:.1f}" y="{T + 14}" text-anchor="middle" fill="#8a6d00">'
                 f'{html.escape(lab)}</text>')
    for i in range(6):   # grid + tick labels
        yv = y0 + (y1 - y0) * i / 5
        xv = x0 + (x1 - x0) * i / 5
        o.append(f'<line x1="{L}" x2="{L + pw}" y1="{Y(yv):.1f}" y2="{Y(yv):.1f}" stroke="#e5e5e5"/>')
        o.append(f'<text x="{L - 6}" y="{Y(yv) + 4:.1f}" text-anchor="end" fill="#666">{yv:,.0f}</text>')
        o.append(f'<text x="{X(xv):.1f}" y="{T + ph + 16}" text-anchor="middle" fill="#666">{xv:g}</text>')
    o.append(f'<rect x="{L}" y="{T}" width="{pw}" height="{ph}" fill="none" stroke="#bbb"/>')
    o.append(f'<text x="{L + pw / 2}" y="{h - 8}" text-anchor="middle">{html.escape(xlabel)}</text>')
    o.append(f'<text transform="translate(16,{T + ph / 2}) rotate(-90)" text-anchor="middle">'
             f'{html.escape(ylabel)}</text>')
    for name, color, xs, ys, dashed in series:
        if name in points_only:
            for x, y in zip(xs, ys):
                o.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="4" fill="{color}"/>')
        else:
            pts = " ".join(f"{X(x):.1f},{Y(y):.1f}" for x, y in zip(xs, ys))
            dash = ' stroke-dasharray="5,4"' if dashed else ""
            o.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.5"{dash}/>')
    lx = L + 10   # legend
    for name, color, _, _, dashed in series:
        if dashed:
            continue
        o.append(f'<rect x="{lx}" y="{T + ph - 18}" width="12" height="12" fill="{color}"/>'
                 f'<text x="{lx + 16}" y="{T + ph - 8}">{html.escape(name)}</text>')
        lx += 16 + 8 * len(name) + 18
    o.append("</svg>")
    return "\n".join(o)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Load-cell offsets and scale from a raw log and known weights.")
    ap.add_argument("csv", help="CSV from tools/log_loadcells.py")
    ap.add_argument("-w", "--weights", required=True, help="weights applied in order, kg, e.g. 0,5,10,20,0")
    ap.add_argument("--min-seconds", type=float, default=2.0, help="shortest steady stretch counted (default 2 s)")
    ap.add_argument("--tol", type=float, default=0.0,
                    help="largest spread of a cell's counts inside a plateau (default: per cell, from its noise)")
    ap.add_argument("-o", "--out", help="output prefix (default: the CSV name without .csv)")
    args = ap.parse_args()

    steps = []   # (cell or None for the whole board, kg)
    for x in args.weights.replace(";", ",").split(","):
        x = x.strip()
        if not x:
            continue
        if ":" in x:
            cell, kg = x.split(":", 1)
            cell = cell.strip().upper()
            if cell not in CELLS:
                sys.exit(f"--weights: unknown cell '{cell}' in '{x}' (use FL, FR, BL, BR)")
            steps.append((cell, float(kg)))
        else:
            steps.append((None, float(x)))
    if not steps:
        sys.exit("--weights: give at least one weight")
    weights = [kg for _, kg in steps]   # total on the board at each step
    per_cell = any(c is not None for c, _ in steps)
    labels = [(f"{c} {kg:g} kg" if (c is not None and kg != 0) else f"{kg:g} kg") for c, kg in steps]
    out = args.out or os.path.splitext(args.csv)[0]

    t, raw, rows = read_log(args.csv)
    total = [sum(v) for v in zip(*(raw[c] for c in CELLS))]
    # tolerance per cell, or --tol for all: the larger of
    #  - its noise: 8 x the median row-to-row step (robust to the weight steps), and
    #  - 12 % of its range over the log (2nd..98th percentile): a weight that wobbles a
    #    little still counts as steady, while steps stay far apart.
    # A cell "differs" from the empty board by more than 25 % of its range.
    tols, span = [], {}
    for c in CELLS:
        v = sorted(raw[c])
        span[c] = v[int(0.98 * (len(v) - 1))] - v[int(0.02 * (len(v) - 1))]
        if args.tol > 0:
            tols.append(args.tol)
        else:
            diffs = sorted(abs(b - a) for a, b in zip(raw[c], raw[c][1:]))
            tols.append(max(8.0 * diffs[len(diffs) // 2], 0.12 * span[c], 50.0))
    tol = max(tols)

    plats = find_plateaus(t, [raw[c] for c in CELLS], args.min_seconds, tols)
    print(f"{len(t)} rows over {t[-1]:.1f} s; tolerance per cell "
          + ", ".join(f"{c} {v:,.0f}" for c, v in zip(CELLS, tols)) + f" counts; {len(plats)} plateau(s) found:")
    for k, (i, j) in enumerate(plats):
        moved = [c for c in CELLS if abs(st.fmean(raw[c][i:j + 1]) - st.fmean(raw[c][plats[0][0]:plats[0][1] + 1]))
                 > max(0.25 * span[c], 2 * tols[CELLS.index(c)])]
        print(f"  #{k + 1}: {t[i]:7.1f} .. {t[j]:7.1f} s  ({j - i + 1} rows)  "
              f"differs from #1 on: {', '.join(moved) if moved else '-'}")
    if len(plats) != len(weights):
        sys.exit(f"\n{len(plats)} plateaus but {len(weights)} weights. Hold each weight longer, "
                 f"or change --tol (now {tol:,.0f}) / --min-seconds (now {args.min_seconds:g}).")

    # per plateau mean (and spread) per cell and for the sum
    names = list(CELLS) + ["sum"]
    data = {c: raw[c] for c in CELLS}
    data["sum"] = total
    means = {c: [st.fmean(data[c][i:j + 1]) for i, j in plats] for c in names}
    sds = {c: [st.pstdev(data[c][i:j + 1]) for i, j in plats] for c in names}

    # Points used per cell: whole-board mode, every step; per-cell mode, the 0 kg steps
    # and the steps loaded over that cell (the sum row always uses every step).
    def used(c, k):
        cell, kg = steps[k]
        return (not per_cell) or (c == "sum") or (kg == 0) or (cell == c)

    results = {}
    for c in names:
        xs = [weights[k] for k in range(len(steps)) if used(c, k)]
        ys = [means[c][k] for k in range(len(steps)) if used(c, k)]
        a, b, r2 = fit_line(xs, ys) if len(set(xs)) > 1 else (st.fmean(ys), 0.0, 0.0)
        zero = [y for x, y in zip(xs, ys) if x == 0]
        offset = st.fmean(zero) if zero else a
        results[c] = {"offset": offset, "intercept": a, "scale": b, "r2": r2, "xs": xs, "ys": ys}

    # table
    print(f"\n{'cell':5} {'offset (counts @0 kg)':>22} {'scale (counts/kg)':>18} {'R^2':>7}   "
          f"mean raw minus offset at its loaded steps")
    for c in names:
        r = results[c]
        pts = ", ".join(f"{x:g} kg: {y - r['offset']:+,.0f}" for x, y in zip(r["xs"], r["ys"]) if x != 0)
        print(f"{c:5} {r['offset']:22,.0f} {r['scale']:18,.1f} {r['r2']:7.4f}   {pts}")
        if r["scale"] < 0 and c != "sum":
            print(f"      ^ {c} counts DOWN with load: its sign (LOAD_CELL_SIGN) is wrong")

    # filtered CSV: only plateau rows, with their weight
    fcsv = out + "_filtered.csv"
    with open(fcsv, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["pc_time", "board_ms", "cell", "weight_kg"] + [f"raw_{c}" for c in CELLS])
        for (i, j), (cell, wk) in zip(plats, steps):
            for k in range(i, j + 1):
                r = rows[k]
                wr.writerow([r["pc_time"], r.get("board_ms", ""), cell or ("" if wk == 0 else "all"), wk]
                            + [r[f"raw_{c}"] for c in CELLS])

    # report
    bands = [(t[i], t[j], lab) for (i, j), lab in zip(plats, labels)]
    ch_raw = svg_chart("Raw counts over time (shaded: the plateaus used)",
                       [(c, COLORS[c], t, raw[c], False) for c in CELLS], "time, s", "raw counts", bands)
    ch_sum = svg_chart("Sum of all four cells", [("sum", COLORS["sum"], t, total, False)], "time, s", "raw counts",
                       bands)
    off_series = []
    wmin, wmax = min(weights), max(weights)
    for c in names:
        if per_cell and c == "sum":
            continue   # the sum mixes cells; its numbers are in the table
        r = results[c]
        off_series.append((c, COLORS[c], r["xs"], [y - r["offset"] for y in r["ys"]], False))
        off_series.append((c + " fit", COLORS[c], [wmin, wmax],
                           [r["intercept"] + r["scale"] * x - r["offset"] for x in (wmin, wmax)], True))
    ch_off = svg_chart("Offset chart: mean raw minus offset at each weight (dots), straight-line fit (dashed)",
                       off_series, "weight on the board, kg", "counts above the 0 kg reading",
                       points_only=tuple(names))
    plabel = "weight over that cell, kg" if per_cell else "weight on the board, kg"
    ch_off = ch_off.replace("weight on the board, kg", plabel)
    rows_html = "".join(
        f"<tr><td style='color:{COLORS[c]}'><b>{c}</b>{f' <span class=s>ch{CHANNEL[c]}</span>' if c in CHANNEL else ''}</td><td>{results[c]['offset']:,.0f}</td>"
        f"<td>{results[c]['scale']:,.1f}</td><td>{results[c]['r2']:.4f}</td>"
        + "".join(f"<td{'' if used(c, k) else ' style=color:#bbb'}>{means[c][k]:,.0f} <span class=s>±{sds[c][k]:,.0f}</span></td>"
                  for k in range(len(steps)))
        + "</tr>" for c in names)
    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>Load-cell offsets: {html.escape(os.path.basename(args.csv))}</title>
<style>body{{font-family:system-ui,sans-serif;margin:24px;color:#222}} table{{border-collapse:collapse;margin:12px 0}}
td,th{{border:1px solid #ddd;padding:4px 10px;text-align:right}} th{{background:#f5f5f5}} .s{{color:#999;font-size:11px}}
.n{{color:#666;font-size:13px;max-width:900px}}</style></head><body>
<h2>Load-cell offsets</h2>
<p class=n>Log <b>{html.escape(args.csv)}</b>: {len(t)} rows over {t[-1]:.1f} s. Steps in order: {html.escape(", ".join(labels))}.
Plateau tolerance {tol:,.0f} counts, shortest plateau {args.min_seconds:g} s. Offset = mean raw count at 0 kg
(or the fit's intercept without a 0 kg step). Scale = counts per kg of weight on the whole board.</p>
<table><tr><th>cell</th><th>offset (counts @ 0 kg)</th><th>scale (counts/kg)</th><th>R²</th>
{"".join(f"<th>{html.escape(lab)}</th>" for lab in labels)}</tr>{rows_html}</table>
<p class=n>Mean raw count (± spread) per step. {"Grey: not used for that cell's fit (weight over another cell)." if per_cell else ""}
A negative scale means the cell counts down under load: its sign in LOAD_CELL_SIGN is wrong.</p>
{ch_off}<br>{ch_raw}<br>{ch_sum}
</body></html>"""
    rep = out + "_report.html"
    with open(rep, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"\nwrote {fcsv}\nwrote {rep}")


if __name__ == "__main__":
    main()
