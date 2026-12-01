"""
Official results of a race, from the text of the FIS/LONGINES result PDF (public document on fis-ski.com).

Reads the output of `pdftotext -layout RESULT.pdf RESULT.txt` and writes a small JSON table:
start order, final times, and the intermediate times of the "PERFORMANCE ANALYSIS BY RANK" pages.
The PDF itself is not kept in the repository; the JSON records where it came from.

Usage
  python3 -I fis_official.py RESULT.txt OUT.json --source URL --race "Beaver Creek, Men's Downhill, 2025-12-04"
"""
import json, re, sys


def seconds(s):
    m = re.fullmatch(r'(?:(\d+):)?(\d{1,2})\.(\d{2})', s)
    return round(int(m.group(1) or 0) * 60 + int(m.group(2)) + int(m.group(3)) / 100, 2) if m else None


def parse(text):
    pages = text.split("\f")
    start, results, dnf, analysis = {}, {}, [], {}
    for page in pages:
        lines = page.splitlines()
        head = " ".join(l.strip() for l in lines[:12])
        if "START LIST" in head:
            for l in lines:
                m = re.match(r'\s*(\d{1,3})\s+(\d{4,8})\s+(.+?)\s+(\d{4})\s+([A-Z]{3})\b', l)
                if m:
                    start[int(m.group(1))] = {"name": m.group(3).strip(), "nsa": m.group(5)}
        elif "OFFICIAL RESULTS" in head:
            out = False
            for l in lines:
                if re.search(r'DID NOT (FINISH|START)|DISQUALIFIED', l):
                    out = l.strip().split(":")[0]
                    continue
                m = re.match(r'\s*(\d{1,3})\s+(\d{1,3})\s+(\d{4,8})\s+(.+?)\s+(\d{4})\s+([A-Z]{3})\s+(\d:\d\d\.\d\d)\b', l)
                if m and not out:
                    results[int(m.group(2))] = {"rank": int(m.group(1)), "name": m.group(4).strip(), "nsa": m.group(6), "time": seconds(m.group(7))}
                    continue
                m = re.match(r'\s*(\d{1,3})\s+(\d{4,8})\s+(.+?)\s+(\d{4})\s+([A-Z]{3})\b', l)
                if m and out:
                    if not any(d["bib"] == int(m.group(1)) for d in dnf):        # a document with several result pages lists them more than once
                        dnf.append({"bib": int(m.group(1)), "name": m.group(3).strip(), "status": out})
        elif "PERFORMANCE ANALYSIS BY RANK" in head:
            cur = None
            for l in lines:
                m = re.match(r'\s*(\d{1,3})\s+(\d{1,3})\s+(.+?)\s+([A-Z]{3})\s+Int1:\s*(\S*)', l)
                if m:
                    cur = analysis.setdefault(int(m.group(2)), {"name": m.group(3).strip(), "splits": {}, "speeds": {}})
                    if seconds(m.group(5)) is not None:          # a timing point without a time is left out (one racer has no Int1)
                        cur["splits"]["Int1"] = seconds(m.group(5))
                elif cur is not None:
                    m = re.search(r'\b(Int[2-9]|Fin):\s+(\S+)', l)
                    if m and seconds(m.group(2)) is not None:
                        cur["splits"][m.group(1)] = seconds(m.group(2))
                if cur is not None:
                    m = re.search(r'\b(Sp\d):\s*([\d.]+)', l)
                    if m:
                        cur["speeds"][m.group(1)] = float(m.group(2))
    return start, results, dnf, analysis


def main():
    src, out = sys.argv[1], sys.argv[2]
    arg = lambda k, d="": sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
    start, results, dnf, analysis = parse(open(src, encoding="utf-8", errors="replace").read())
    racers = []
    for bib in sorted(start):
        r = {"bib": bib, **start[bib]}
        if bib in results:
            r.update(rank=results[bib]["rank"], time=results[bib]["time"])
        if bib in analysis:
            r["splits"] = analysis[bib]["splits"]; r["speeds_kmh"] = analysis[bib]["speeds"]
        for d in dnf:
            if d["bib"] == bib:
                r["status"] = d["status"]
        racers.append(r)
    # consistency: the finish time of the analysis pages must equal the result list
    bad = [r["bib"] for r in racers if "time" in r and r.get("splits", {}).get("Fin") != r["time"]]
    text = open(src, encoding="utf-8", errors="replace").read()
    m = re.search(r'Course Length\s+(\d+)\s*m', text)
    names = sorted({k for r in racers for k in r.get("splits", {})}, key=lambda k: (k == "Fin", k))
    doc = {"race": arg("--race"), "source": arg("--source"), "note": "Parsed from the public FIS/LONGINES result document; times in seconds.",
           "course_length_m": int(m.group(1)) if m else None,
           "n_start_list": len(start), "n_finished": len(results), "not_finished": dnf, "split_names": names, "racers": racers}
    json.dump(doc, open(out, "w"), indent=1, ensure_ascii=False)
    print(f"start list {len(start)}, finished {len(results)}, not finished {[(d['bib'], d['status']) for d in dnf]}, with intermediate times {len(analysis)}")
    print("finish time differs between result list and analysis pages for bibs:", bad or "none")
    w = min((r for r in racers if "time" in r), key=lambda r: r["time"]); print("winner:", w["bib"], w["name"], w["time"], w.get("splits"))


if __name__ == "__main__":
    main()
