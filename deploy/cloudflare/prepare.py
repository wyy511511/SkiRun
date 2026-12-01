#!/usr/bin/env python3
"""Build the hosted site, without modifying app/ or uploading anything.

One copy of the player (app/index.html) serves three pages:
  /            Super-G: app/data, with names, times and average speeds from the official result document
  /downhill/   Downhill: app/downhill/data (written by analysis/pipeline/export_coach.py)
  /dh/         the automatic pipeline's frozen blind-test output on the Downhill video, shown as it was (ten runs)
plus /report.html (report_en.html: method, benchmark, limits) and /findings.html (an earlier research memo).

The page itself decides what it can do: on this read-only site it keeps start corrections in the visitor's browser.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / '.generated'
FPS = 60000 / 1001
sys.path.insert(0, str(ROOT / 'analysis/pipeline'))
from export_coach import enrich  # names, official time, average speed  (noqa: E402)

ICON = '<head>\n<link rel="icon" href="/favicon.svg" type="image/svg+xml">'
RACES = [('Super-G', '/'), ('Downhill', '/downhill/'), ('Test race (results only)', '/zauchensee.html')]
BLIND_NOTICE = ('Frozen blind-test output, shown as the program produced it. Scoring against the official results later showed: '
                'the start times on this page are about 17.5 s late, run 67 is a replay of the winner\'s run, and gaps between runs are off by about 0.6 s on average. '
                'The corrected page is "Downhill"; the numbers are in the detailed report.')


def read_js(folder, name):
    text = (folder / (name + '.js')).read_text()
    return json.loads(text[text.index('{'):].strip().rstrip(';'))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def page():
    html = (ROOT / 'app/index.html').read_text()
    if html.count('<head>') != 1:
        raise RuntimeError('app/index.html: expected exactly one <head>')
    return html.replace('<head>', ICON, 1)        # a site icon, so browsers do not log a 404 for /favicon.ico


def nav(current):
    return [{'label': label, 'href': href, **({'current': True} if href == current else {})} for label, href in RACES]


def build_dataset(*, data_dir, media_root, public, keys, bibs, ann, mom, overrides, official=None, thumb_cache, make_thumbs):
    """One data set: pick the runs, add what the page should say about itself, write page and data, list the media."""
    sg, lm, sv = [read_js(data_dir, x) for x in ['runs', 'landmarks', 'start_views']]
    ref_over = overrides.pop('ref', {})
    sg.update(overrides); sg['ref'].update(ref_over); sg['sections'] = []
    if official:                                     # names, results and average speed from the official document
        doc = json.loads(official.read_text()); by_bib = {q['bib']: q for q in doc['racers']}
        for r in sg['runs']:
            if r['bib'] in by_bib:
                enrich(r, by_bib[r['bib']], doc.get('course_length_m'))
        sg['course_length_m'] = doc.get('course_length_m')
    wanted = set(bibs) if bibs else {r['bib'] for r in sg['runs']}
    if sg['ref']['bib'] not in wanted:
        raise ValueError('Include the reference run so position alignment retains its reference.')
    runs = {r['bib']: r for r in sg['runs'] if r['bib'] in wanted}
    if set(runs) != wanted:
        raise ValueError('Unknown bib in selection')
    sg['runs'] = list(runs.values())
    sg['subtitle'] = sg.get('subtitle', '').replace('{n}', str(len(runs)))
    keep = lambda d: {k: v for k, v in d.items() if int(k) in wanted}
    ann['starts'] = keep(ann['starts'])
    lm['starts'] = keep(lm.get('starts', {}))
    for name in ['views', 'replay_shown']:
        sv[name] = keep(sv.get(name, {}))

    def subset(items, bib_key, time_key):
        result = []
        for item in items:
            item['hits'] = keep(item.get('hits', {}))
            if not item['hits']:
                continue
            if item[bib_key] not in wanted:
                candidates = sorted(item['hits'], key=lambda b: (item['hits'][b].get('cls') not in ['ok', 'src'], int(b)))
                b = candidates[0]
                item['original_source'] = {'bib': item[bib_key], 't': item[time_key]}
                item[bib_key], item[time_key] = int(b), item['hits'][b]['t']
            result.append(item)
        return result

    lm['landmarks'] = subset(lm['landmarks'], 'src_bib', 't_src')
    mom['moments'] = subset(mom['moments'], 'bib', 't')
    (public / 'data').mkdir(parents=True, exist_ok=True)
    for name, var, data in [('runs', 'SG', sg), ('landmarks', 'SG_LM', lm), ('start_views', 'SG_SV', sv)]:
        (public / 'data' / (name + '.js')).write_text('window.' + var + ' = ' + json.dumps(data, ensure_ascii=False, separators=(',', ':')) + ';\n')
    write_json(public / 'data/initial-annotations.json', ann)
    write_json(public / 'data/initial-moments.json', mom)
    (public / 'index.html').write_text(page())

    requests = {}
    def frame(bib, time, width):
        # Match the frontend's toFixed(3), then the local server's frame formula.
        t = float(f'{time:.3f}')
        run = runs[bib]
        k = int((t - run['clip_start']) * FPS + 1e-6)
        if not 1 <= k <= int(run['clip_dur'] * FPS) - 2:
            raise ValueError(f'Invalid thumbnail frame: bib={bib} t={t}')
        requests[f'{keys}thumbs/b{bib:02d}_{k}_{width}.jpg'] = (bib, k, width)
    for item in lm['landmarks']:
        for width in [160, 480]:
            frame(item['src_bib'], item['t_src'], width)
        for bib, hit in item['hits'].items():
            frame(int(bib), hit['t'], 240)
    for item in mom['moments']:
        for width in [160, 480]:
            frame(item['bib'], item['t'], width)
        for bib, hit in item['hits'].items():
            frame(int(bib), hit['t'], 240)
    if not sg.get('no_start_views'):                 # the start panel shows one frame per run
        for bib, run in runs.items():
            start = run['push']
            if run['rel'] == 'weak' and str(bib) in lm['starts']:
                start = lm['starts'][str(bib)]['t']
            a = ann['starts'].get(str(bib), {})
            if a.get('status') == 'corrected':
                start = a['start']
            frame(bib, sv.get('replay_shown', {}).get(str(bib), start) - 0.15, 240)

    media = []
    for bib, run in runs.items():
        p = media_root / run['clip']
        if not p.is_file():
            raise FileNotFoundError(p)
        media.append({'key': keys + run['clip'], 'file': str(p.relative_to(ROOT)), 'size': p.stat().st_size, 'content_type': 'video/mp4'})
    ffmpeg = shutil.which('ffmpeg')
    def thumbnail(entry):
        key, (bib, k, width) = entry
        dest = OUT / 'media' / key
        cached = thumb_cache / Path(key).name if thumb_cache else None
        dest.parent.mkdir(parents=True, exist_ok=True)
        if make_thumbs and not dest.exists():
            if cached is not None and cached.exists():
                shutil.copy2(cached, dest)
            elif ffmpeg:
                subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-ss', f'{(k - 0.5) / FPS:.4f}', '-i', str(media_root / runs[bib]['clip']), '-frames:v', '1', '-vf', f'scale={width}:-2', '-q:v', '5', '-y', str(dest)], check=True, timeout=30)
            else:
                raise RuntimeError('Install ffmpeg to generate uncached thumbnails')
        return {'key': key, 'file': str(dest.relative_to(ROOT)), 'size': dest.stat().st_size if dest.exists() else None, 'content_type': 'image/jpeg'}
    with ThreadPoolExecutor(max_workers=6) as pool:
        media.extend(pool.map(thumbnail, sorted(requests.items())))
    return media, len(requests), sorted(runs)


def build(bibs, make_thumbs):
    public = OUT / 'public'
    if public.exists():
        shutil.rmtree(public)  # This directory contains only this builder's output.
    public.mkdir(parents=True, exist_ok=True)
    report = ROOT / 'report_en.html'
    common = {'report': '/report.html'} if report.is_file() else {}
    datasets = {}

    media, n_thumbs, sg_bibs = build_dataset(
        data_dir=ROOT / 'app/data', media_root=ROOT / 'app', public=public, keys='', bibs=bibs,
        ann=json.loads((ROOT / 'analysis/data/sg_start_annotations.json').read_text()),
        mom=json.loads((ROOT / 'analysis/data/sg_moments.json').read_text()),
        overrides={**common, 'title': 'Super-G · Beaver Creek, 5 Dec 2025', 'races': nav('/'), 'ref': {'label': 'Fastest'},
                   'tour_mark': 'L01',                # the landmark the guide clicks as its example: the start
                   'subtitle': '{n} athletes · starts checked on video · landmarks found automatically'},
        official=ROOT / 'analysis/data/official/sg_2025-12-05_official.json',
        thumb_cache=ROOT / 'analysis/cache/thumbs', make_thumbs=make_thumbs)

    coach = ROOT / 'app/downhill'
    if (coach / 'data/runs.js').is_file() and not all((coach / r['clip']).is_file() for r in read_js(coach / 'data', 'runs')['runs']):
        print('Downhill page skipped: clips are missing in app/downhill/clips (cut them with analysis/prototypes/make_clips.py)')
    elif (coach / 'data/runs.js').is_file():
        m, t, b = build_dataset(
            data_dir=coach / 'data', media_root=coach, public=public / 'downhill', keys='downhill/', bibs=None,
            ann={'note': 'No published corrections: starts come from the broadcast clock.', 'starts': {}}, mom={'moments': []},
            overrides={**common, 'races': nav('/downhill/'), 'tour_mark': 'L22'}, thumb_cache=None, make_thumbs=make_thumbs)
        media += m; datasets['downhill'] = {'bibs': b, 'thumbnail_count': t}

    blind = ROOT / 'app/dh/data'
    if (blind / 'publish.json').is_file():
        pub = json.loads((blind / 'publish.json').read_text())
        m, t, b = build_dataset(
            data_dir=blind, media_root=ROOT / 'app/dh', public=public / 'dh', keys='dh/', bibs=pub['publish'],
            ann={'note': 'Blind test: no manual annotation.', 'starts': {}}, mom={'moments': []},
            overrides={**common, 'title': 'Blind-test snapshot · Downhill', 'notice': BLIND_NOTICE, 'unit': {'pre': 'Run ', 'post': ''},
                       'subtitle': f'frozen automatic output, {len(pub["publish"])} of the 67 runs it listed, not corrected',
                       'start_note': 'estimated automatically; scoring later showed it is about 17.5 s late', 'hide_start_pm': True,
                       'ref': {'label': 'Fastest by the program\'s own estimate'},
                       'races': nav('') + [{'label': 'Blind test', 'href': '/dh/', 'current': True}]},
            thumb_cache=None, make_thumbs=make_thumbs)
        for path in [public / 'dh/data/runs.js']:    # the frozen file carries a few Chinese notes; the page is English
            path.write_text(path.read_text().replace('"弱候选"', '"weak candidate"'))
        media += m; datasets['dh'] = {'bibs': b, 'thumbnail_count': t}

    (public / 'favicon.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#1f5fbf"/>'
                                        '<path d="M9 6c8 3 10 7 5 11s-3 8 9 10" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"/></svg>\n')
    if report.is_file():
        shutil.copy2(report, public / 'report.html')
    case = ROOT / 'case_zauchensee.html'             # results of the third race (analysis/pipeline/export_case.py); no video of it is packaged
    if case.is_file():
        shutil.copy2(case, public / 'zauchensee.html')
    memo = (ROOT / 'astra_ultra_findings.html').read_text()
    if memo.count('<head>') == 1:
        memo = memo.replace('<head>', ICON, 1)
    # Keep citations on the web and in-page anchors; workspace references are not deployed.
    memo = re.sub(r'<a\b([^>]*?)href="([^\"]+)"([^>]*)>(.*?)</a>',
                  lambda m: m.group(0) if m.group(2).startswith(('https://', 'http://', '#')) else '<span title="local workspace file, not published">' + m.group(4) + '</span>', memo, flags=re.S)
    (public / 'findings.html').write_text(memo)
    (public / 'robots.txt').write_text('User-agent: *\nDisallow: /\n')
    assets = list(p for p in public.rglob('*') if p.is_file())
    if any(p.stat().st_size > 25 * 1024**2 for p in assets):
        raise ValueError('An asset exceeds the Workers 25 MiB limit')
    manifest = {'bibs': sg_bibs, 'mode': 'read-only', 'assets_bytes': sum(p.stat().st_size for p in assets), 'media_bytes': sum(p['size'] or 0 for p in media),
                'thumbnail_count': n_thumbs, 'datasets': datasets, 'complete': all(p['size'] for p in media), 'objects': media}
    write_json(OUT / 'manifest.json', manifest)
    print(json.dumps({k: (v if k != 'datasets' else {n: {'runs': len(d['bibs']), 'thumbnails': d['thumbnail_count']} for n, d in v.items()})
                      for k, v in manifest.items() if k not in ('objects', 'bibs')} | {'super_g_runs': len(sg_bibs)}, ensure_ascii=False, indent=2))
    print('Prepared locally. No upload or deployment has taken place.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bibs', default='all', help='Super-G bibs to publish, comma-separated, or "all"; include the reference (6)')
    parser.add_argument('--thumbnails', action='store_true', help='Copy cached frames or generate missing JPEGs with ffmpeg')
    parser.add_argument('--out', help='Build into this folder inside the repository instead of .generated, for a trial build '
                                      'that must not replace the package to deploy (for example .generated/trial)')
    args = parser.parse_args()
    if args.out:
        OUT = Path(args.out).resolve()
    build(None if args.bibs == 'all' else list(dict.fromkeys(int(x) for x in args.bibs.split(','))), args.thumbnails)
