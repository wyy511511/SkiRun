"""
Super-G course model from the optional course-set spreadsheet (Beaver Creek, 2025-12-05).

What it does
  1. Parses the .xlsx with the standard library (no openpyxl needed).
  2. Builds a 1-D course model: cumulative distance, elevation, pitch, slope, gate type/angle.
  3. Splits the course into coaching sections from the pitch profile.
  4. Runs a point-mass physics model (gravity - air drag - glide friction - turn drag proportional
     to the cornering force in each gate's turn) and calibrates the turn-drag coefficient so the
     modelled run time matches a measured run time.
     This yields an EXPECTED speed profile and expected gate-passage times (a prior, not a measurement).
  5. Writes course JSON/CSV and a profile chart.

Usage
  python3 -I course_model.py COURSE.xlsx OUT_DIR [--target-time 71.3]

Assumptions (all stated in the output):
  * "Distance [m]" is the straight-line distance from the previous gate (or start) to this gate.
    Pitch = Drop/Distance is treated as sin(slope). Real skier paths are longer (arcs), so
    distance-based speeds are slight UNDER-estimates.
  * Physics constants: mass 100 kg (athlete+kit), air density 0.90 kg/m^3 (~2,800 m altitude),
    drag area 0.30 m^2 (band 0.22-0.40, turn drag refitted for each), glide friction 0.04, start 3 m/s.
  * Turn radius per gate = (mean of adjacent gate distances) / |angle in radians|.
  * The model is a PRIOR for interpolation, gate-number estimates and sanity bounds - never shown
    to coaches as a measurement.
"""
import zipfile, re, sys, json, math, os, xml.etree.ElementTree as ET
import numpy as np

NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}

def read_gates(path):
    z = zipfile.ZipFile(path)
    ss = [''.join(t.text or '' for t in si.iter('{%s}t' % NS['m']))
          for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si', NS)]
    root = ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
    rows = []
    for row in root.iter('{%s}row' % NS['m']):
        vals = {}
        for c in row.findall('m:c', NS):
            col = re.match(r'[A-Z]+', c.get('r')).group()
            v = c.find('m:v', NS)
            if v is None or c.find('m:f', NS) is not None:
                continue                      # skip empty cells and the (uncached) SUM row
            vals[col] = ss[int(v.text)] if c.get('t') == 's' else float(v.text)
        rows.append(vals)
    gates = []
    for r in rows[1:]:
        if 'A' not in r and r.get('C') != 'Finish':
            continue
        if 'D' not in r:
            continue
        gates.append(dict(
            gate=int(r['A']) if 'A' in r else None, color=r.get('B'), type=r.get('C'),
            dist=r['D'], hoff=r.get('E', 0.0), bearing=r.get('F', 0.0),
            drop=r['G'], pitch=r['H'], angle=r.get('I')))
    return gates

def build_course(gates):
    s = z = 0.0
    for g in gates:
        s += g['dist']; z -= g['drop']
        g['cum_dist'] = round(s, 2)
        g['elev_rel_start'] = round(z, 2)
        g['slope_deg'] = round(math.degrees(math.asin(min(g['pitch'], 0.99))), 1)
        g['label'] = 'Finish' if g['type'] == 'Finish' else f"G{g['gate']}"
    return gates

def sections(gates):
    """Coaching sections from the pitch profile (3-segment smoothed), thresholds 0.38 / 0.22."""
    p = np.array([g['pitch'] for g in gates])
    sm = np.convolve(np.pad(p, 1, mode='edge'), np.ones(3) / 3, mode='valid')
    cls = np.where(sm >= 0.38, 'steep', np.where(sm >= 0.22, 'moderate', 'flat'))
    # merge runs, absorb 1-segment blips into neighbours
    for i in range(1, len(cls) - 1):
        if cls[i] != cls[i - 1] and cls[i] != cls[i + 1] and cls[i - 1] == cls[i + 1]:
            cls[i] = cls[i - 1]
    out, start = [], 0
    for i in range(1, len(cls) + 1):
        if i == len(cls) or cls[i] != cls[start]:
            seg = gates[start:i]
            d = sum(g['dist'] for g in seg); v = sum(g['drop'] for g in seg)
            out.append(dict(kind=str(cls[start]), from_=seg[0]['label'], to=seg[-1]['label'],
                            start_m=round(seg[0]['cum_dist'] - seg[0]['dist'], 1), end_m=seg[-1]['cum_dist'],
                            length_m=round(d, 1), drop_m=round(v, 1), mean_pitch=round(v / d, 3),
                            delayed=[g['gate'] for g in seg if g['type'] == 'Delayed'],
                            max_turn_deg=max((abs(g['angle']) for g in seg if g['angle'] is not None), default=0)))
            start = i
    return out

def turn_curvature(gates):
    """Curvature (1/m) of the turn around each gate: |angle| spread from mid incoming to mid outgoing segment."""
    kap = []
    for j, g in enumerate(gates):
        nxt = gates[j + 1]['dist'] if j + 1 < len(gates) else g['dist']
        kap.append(math.radians(abs(g['angle'] or 0.0)) / ((g['dist'] + nxt) / 2))
    return kap

def simulate(gates, CdA=0.30, mu_turn=0.2, mu_glide=0.04, m=100.0, rho=0.90, v0=3.0, ds=0.25, g0=9.81, kick=None):
    """Point mass along the course. Forces per unit mass:
         gravity  g*sin(slope)
         glide    mu_glide * g*cos(slope)                 (ski-snow friction, ~0.04)
         turning  mu_turn  * kappa*v^2                     (energy lost per unit cornering force: carving + skidding)
         air      rho*CdA*v^2 / (2m)
    kappa (turn curvature) comes from each gate's angle spread over the half-segments around it,
    so faster/sharper turns dissipate more energy, while straight glides only pay glide + air."""
    k = rho * CdA / (2 * m); kap = turn_curvature(gates)
    v, t, s = v0, 0.0, 0.0
    prof_s, prof_v, prof_t, at_gate = [0.0], [v0], [0.0], []
    for i, g in enumerate(gates):
        sin = min(g['drop'] / g['dist'], 0.99); cos = math.sqrt(1 - sin * sin)
        n = max(1, int(math.ceil(g['dist'] / ds))); h = g['dist'] / n
        for step in range(n):
            kp = (kap[i - 1] if i > 0 else 0.0) if step < n / 2 else kap[i]
            a = g0 * sin - mu_glide * g0 * cos - mu_turn * kp * v * v - k * v * v
            vn = math.sqrt(max(v * v + 2 * a * h, 0.01))
            t += h / ((v + vn) / 2); v = vn; s += h
            prof_s.append(s); prof_v.append(v); prof_t.append(t)
        at_gate.append((g['label'], s, t, v))
        if kick and kick[0] == i:
            v = max(v - kick[1], 0.1)          # perturbation: lose kick[1] m/s right after gate i
    return np.array(prof_s), np.array(prof_v), np.array(prof_t), at_gate

def fit_mu(gates, target, CdA, mu_glide=0.04):
    """Fit the turn-drag coefficient so the modelled run time equals the measured one."""
    lo, hi = 0.0, 3.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if simulate(gates, CdA, mid, mu_glide)[2][-1] < target else (lo, mid)
    return (lo + hi) / 2

def speed_loss_cost(gates, CdA, mu_turn, dv_kmh=1.0):
    """Finish-time cost (s) of losing dv_kmh of speed right after each gate - where carrying speed matters most."""
    base = simulate(gates, CdA, mu_turn)[2][-1]
    return [simulate(gates, CdA, mu_turn, kick=(i, dv_kmh / 3.6))[2][-1] - base for i in range(len(gates) - 1)]

def max_speed_bound(v_prev_ms, drop_m, g0=9.81):
    """Energy-conservation ceiling: no skier can exceed this at the next gate (no losses at all)."""
    return math.sqrt(v_prev_ms ** 2 + 2 * g0 * drop_m)

def segment_speed(dist_m, dt_s, sigma_t=1/59.94):
    """Speed from two gate-passage times (field-accurate). Returns (km/h, +/- km/h) from timing error only;
    add the line-length bias separately (skier path > straight gate-to-gate distance)."""
    v = dist_m / dt_s
    return v * 3.6, v * 3.6 * math.sqrt(2) * sigma_t / dt_s

def terminal_speed(g, CdA=0.30, mu=0.04, m=100.0, rho=0.90, g0=9.81):
    """Speed at which gravity is balanced by friction + drag on this segment (ignoring turn losses)."""
    sin = min(g['drop'] / g['dist'], 0.99); cos = math.sqrt(1 - sin * sin)
    drive = g0 * (sin - mu * cos)
    return math.sqrt(drive * 2 * m / (rho * CdA)) if drive > 0 else 0.0

def chart(gates, secs, prof, band, out_png, target):
    import cv2
    W, H = 1600, 900; img = np.full((H, W, 3), 255, np.uint8)
    L, R = 90, 30; T1, B1 = 60, 400; T2, B2 = 470, 830
    S = gates[-1]['cum_dist']; X = lambda s: int(L + s / S * (W - L - R))
    zmin = min(g['elev_rel_start'] for g in gates)
    Y1 = lambda z: int(T1 + (0 - z) / (0 - zmin) * (B1 - T1))
    col = {'steep': (200, 205, 250), 'moderate': (225, 235, 235), 'flat': (205, 240, 210)}
    for sc in secs:
        cv2.rectangle(img, (X(sc['start_m']), T1), (X(sc['end_m']), B2), col[sc['kind']], -1)
        cv2.putText(img, f"{sc['kind']} {sc['from_']}-{sc['to']}", (X(sc['start_m']) + 4, T1 + 16 + 14 * (secs.index(sc) % 2)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (60, 60, 60), 1, cv2.LINE_AA)
    pts = [(X(0), Y1(0))] + [(X(g['cum_dist']), Y1(g['elev_rel_start'])) for g in gates]
    cv2.polylines(img, [np.array(pts)], False, (40, 40, 40), 2, cv2.LINE_AA)
    for g in gates:
        p = (X(g['cum_dist']), Y1(g['elev_rel_start']))
        c = (40, 40, 220) if g['color'] == 'RED' else (200, 90, 30) if g['color'] == 'BLUE' else (0, 0, 0)
        cv2.circle(img, p, 6 if g['type'] == 'Delayed' else 4, c, -1, cv2.LINE_AA)
        if g['type'] == 'Delayed': cv2.putText(img, f"D{g['gate']}", (p[0] - 10, p[1] - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        elif g['gate'] and g['gate'] % 5 == 0: cv2.putText(img, f"G{g['gate']}", (p[0] + 6, p[1] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.putText(img, "Finish", (X(S) - 55, Y1(gates[-1]['elev_rel_start']) - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
    for z in range(0, int(zmin) - 1, -100):
        cv2.putText(img, f"{z} m", (10, Y1(z) + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (80, 80, 80), 1, cv2.LINE_AA)
        cv2.line(img, (L - 6, Y1(z)), (L, Y1(z)), (80, 80, 80), 1)
    cv2.putText(img, "Elevation vs. course distance (from spreadsheet)  -  red/blue = gate colour, D = delayed gate", (L, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1, cv2.LINE_AA)
    # speed panel
    s, v, t = prof; vk = v * 3.6; vmax = 130
    Y2 = lambda kmh: int(B2 - kmh / vmax * (B2 - T2))
    lo, hi = band
    poly = [(X(a), Y2(b)) for a, b in zip(lo[0], lo[1] * 3.6)] + [(X(a), Y2(b)) for a, b in zip(hi[0][::-1], hi[1][::-1] * 3.6)]
    ov = img.copy(); cv2.fillPoly(ov, [np.array(poly)], (230, 200, 160)); img = cv2.addWeighted(ov, 0.6, img, 0.4, 0)
    cv2.polylines(img, [np.array([(X(a), Y2(b)) for a, b in zip(s[::8], vk[::8])])], False, (150, 60, 0), 2, cv2.LINE_AA)
    for kmh in range(0, vmax + 1, 20):
        cv2.putText(img, f"{kmh}", (40, Y2(kmh) + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (80, 80, 80), 1, cv2.LINE_AA)
        cv2.line(img, (L - 6, Y2(kmh)), (W - R, Y2(kmh)), (225, 225, 225), 1)
    for g in gates[4::5]:
        i = np.searchsorted(s, g['cum_dist']); cv2.putText(img, f"{t[min(i, len(t)-1)]:.1f}s", (X(g['cum_dist']) - 16, Y2(vk[min(i, len(vk)-1)]) - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (150, 60, 0), 1, cv2.LINE_AA)
    cv2.putText(img, f"MODELLED speed (km/h) - physics prior calibrated to a {target:.1f} s run; band = drag/friction variants. Labels: expected elapsed time.", (L, T2 - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
    for m_ in range(0, int(S) + 1, 200):
        cv2.putText(img, f"{m_} m", (X(m_) - 14, B2 + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (80, 80, 80), 1, cv2.LINE_AA)
    cv2.imwrite(out_png, img)

def main():
    xlsx, out = sys.argv[1], sys.argv[2]
    target = float(sys.argv[sys.argv.index('--target-time') + 1]) if '--target-time' in sys.argv else 71.3
    os.makedirs(out, exist_ok=True)
    gates = build_course(read_gates(xlsx)); secs = sections(gates)
    S = gates[-1]['cum_dist']; Z = -gates[-1]['elev_rel_start']
    print(f"Course: {len(gates)-1} gates + finish | {S:.1f} m | drop {Z:.1f} m | mean pitch {Z/S:.3f}")
    print("\nCoaching sections (from pitch profile):")
    for sc in secs:
        print(f"  {sc['kind']:9s} {sc['from_']:>4s}-{sc['to']:<6s} {sc['start_m']:6.0f}-{sc['end_m']:6.0f} m  len {sc['length_m']:5.0f} m  drop {sc['drop_m']:5.1f} m  pitch {sc['mean_pitch']:.3f}  delayed {sc['delayed'] or '-'}  max turn {sc['max_turn_deg']:.0f} deg")
    # physics prior: fix a realistic drag area, fit the effective friction (carving+skidding) to the run time
    combos = {'nominal': 0.30, 'low-drag': 0.22, 'high-drag': 0.40}
    res = {name: (fit_mu(gates, target, cda_), cda_) for name, cda_ in combos.items()}
    res = {name: (mu_, cda_, simulate(gates, cda_, mu_)) for name, (mu_, cda_) in res.items()}
    mu, cda, (s, v, t, at) = res['nominal']
    # energy budget (per kg) for the nominal model
    kap = turn_curvature(gates); E_pot = 9.81 * Z; E_kin = 0.5 * v[-1] ** 2
    E_air = float(np.sum(0.90 * cda / 200 * (v[1:] ** 2) * np.diff(s)))
    print(f"\nPhysics prior (100 kg, air density 0.90, drag area {cda:.2f} m^2) calibrated to a {target:.1f} s run:")
    sin_ = np.array([min(g['drop'] / g['dist'], 0.99) for g in gates])
    seg = np.searchsorted(np.cumsum([g['dist'] for g in gates]), s[1:] - 1e-9)
    E_glide = float(np.sum(0.04 * 9.81 * np.sqrt(1 - sin_[np.minimum(seg, len(gates) - 1)] ** 2) * np.diff(s)))
    E_turn = E_pot - E_air - E_glide - E_kin
    print(f"  turn-drag coefficient (fitted) = {mu:.3f} with glide friction 0.04  [drag 0.22 -> {res['low-drag'][0]:.3f}; drag 0.40 -> {res['high-drag'][0]:.3f}]")
    print(f"  energy budget per kg: potential {E_pot:.0f} J -> air {E_air:.0f} J ({E_air/E_pot*100:.0f}%), glide {E_glide:.0f} J ({E_glide/E_pot*100:.0f}%),"
          f" turning {E_turn:.0f} J ({E_turn/E_pot*100:.0f}%), kinetic at finish {E_kin:.0f} J ({E_kin/E_pot*100:.0f}%)")
    print(f"  mean speed {S/target*3.6:.1f} km/h (straight-line course) | modelled max {v.max()*3.6:.1f} km/h at {s[v.argmax()]:.0f} m")
    spread = [max(abs(res[k][2][3][i][2] - at[i][2]) for k in ('low-drag', 'high-drag')) for i in range(len(at))]
    print(f"  model-only gate-time uncertainty (parameter trade-off): max +/-{max(spread):.2f} s (at {at[int(np.argmax(spread))][0]})")
    print("\n  gate   dist_m  exp_time_s  exp_speed_kmh  pitch  |angle|  turn_radius_m")
    for j, (g, (lab, sg, tg, vg)) in enumerate(zip(gates, at)):
        g['model_time_s'] = round(tg, 2); g['model_speed_kmh'] = round(vg * 3.6, 1)
        g['turn_radius_m'] = round(1 / kap[j], 0) if kap[j] > 0 else None
        g['model_time_band_s'] = round(spread[j], 2)
        if g['gate'] in (1, 4, 5, 10, 13, 14, 19, 23, 26, 28, 29, 30, 31, 32, 34, 37) or g['type'] == 'Finish':
            print(f"  {lab:>6s} {sg:7.0f}  {tg:9.2f}  {vg*3.6:12.1f}  {g['pitch']:.3f}  {abs(g['angle'] or 0):5.1f}  {g['turn_radius_m'] or '-':>8}")
    cost = speed_loss_cost(gates, cda, mu)
    for g, cst in zip(gates, cost + [None]): g['cost_per_kmh_lost_s'] = None if cst is None else round(cst, 3)
    order = sorted(range(len(cost)), key=lambda i: -cost[i])
    print("\n  Where carrying speed matters most (finish-time cost of losing 1 km/h right after the gate):")
    print("   most costly :", ", ".join(f"{gates[i]['label']} {cost[i]*1000:.0f} ms" for i in order[:6]))
    print("   least costly:", ", ".join(f"{gates[i]['label']} {cost[i]*1000:.0f} ms" for i in order[-4:]))
    c = mu
    meta = dict(source=os.path.basename(xlsx), total_m=S, drop_m=Z, target_time_s=target, model=dict(
        mass_kg=100, rho=0.90, CdA=cda, mu_glide=0.04, mu_turn_fit=round(mu, 4), v0_ms=3.0,
        note="Expected profile from a point-mass model calibrated to one run time. A PRIOR for interpolation and sanity bounds, not a measurement."),
        assumptions=["Distance = straight line from previous gate/start; skier path is longer, so distance/time speeds are slight under-estimates",
                     "Pitch treated as sin(slope)", "Angle column definition undocumented; used only as turn severity (|angle|)"])
    json.dump(dict(meta=meta, gates=gates, sections=secs), open(os.path.join(out, 'course_sg.json'), 'w'), indent=1)
    with open(os.path.join(out, 'course_sg.csv'), 'w') as f:
        keys = ['label', 'gate', 'color', 'type', 'dist', 'cum_dist', 'drop', 'elev_rel_start', 'pitch', 'slope_deg', 'hoff', 'angle', 'turn_radius_m', 'model_time_s', 'model_time_band_s', 'model_speed_kmh', 'cost_per_kmh_lost_s']
        f.write(','.join(keys) + '\n')
        for g in gates: f.write(','.join('' if g.get(k) is None else str(g.get(k)) for k in keys) + '\n')
    lo = res['high-drag'][2]; hi = res['low-drag'][2]
    chart(gates, secs, (s, v, t), ((lo[0][::8], lo[1][::8]), (hi[0][::8], hi[1][::8])), os.path.join(out, 'course_profile.png'), target)
    print("\nwrote", os.path.join(out, 'course_sg.json'), os.path.join(out, 'course_sg.csv'), os.path.join(out, 'course_profile.png'))

if __name__ == '__main__':
    main()
