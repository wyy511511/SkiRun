#!/usr/bin/env python3
"""Build a read-only Cloudflare demo, without modifying app/ or uploading anything."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / '.generated'
FPS = 60000 / 1001


def read_js(name):
    text = (ROOT / 'app/data' / (name + '.js')).read_text()
    return json.loads(text[text.index('{'):].strip().rstrip(';'))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def patch_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError('Frontend changed; review read-only patch: ' + old[:100])
    return text.replace(old, new, 1)


def build(bibs, make_thumbs):
    sg, lm, sv = [read_js(x) for x in ['runs', 'landmarks', 'start_views']]
    wanted = set(bibs)
    if sg['ref']['bib'] not in wanted:
        raise ValueError('Include reference bib 6 so position alignment retains its reference.')
    runs = {r['bib']: r for r in sg['runs'] if r['bib'] in wanted}
    if set(runs) != wanted:
        raise ValueError('Unknown bib in selection')
    sg['runs'] = list(runs.values())
    ann = json.loads((ROOT / 'analysis/data/sg_start_annotations.json').read_text())
    mom = json.loads((ROOT / 'analysis/data/sg_moments.json').read_text())
    keep = lambda d: {k: v for k, v in d.items() if int(k) in wanted}
    ann['starts'] = keep(ann['starts'])
    for name in ['starts']:
        lm[name] = keep(lm.get(name, {}))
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
    public = OUT / 'public'
    if public.exists():
        shutil.rmtree(public)  # This directory contains only this builder's output.
    public.mkdir(parents=True, exist_ok=True)
    for name, var, data in [('runs', 'SG', sg), ('landmarks', 'SG_LM', lm), ('start_views', 'SG_SV', sv)]:
        (public / 'data').mkdir(exist_ok=True)
        (public / 'data' / (name + '.js')).write_text('window.' + var + ' = ' + json.dumps(data, ensure_ascii=False, separators=(',', ':')) + ';\n')
    write_json(public / 'data/initial-annotations.json', ann)
    write_json(public / 'data/initial-moments.json', mom)

    html = (ROOT / 'app/index.html').read_text()
    html = patch_once(html, 'async function saveAnn(r, status, extra) {', 'async function saveAnn(r, status, extra) {\n  setSave("只读演示：标注编辑暂未开放", "warn"); return;')
    html = patch_once(html, 'pOk.addEventListener("click", async () => {', 'pOk.addEventListener("click", async () => {\n    return; // Cloud demo has no compute or write backend.')
    html = patch_once(html, 'if (k.kind === "moment") { const del', 'if (false) { const del')
    html = patch_once(html, '  el.appendChild(srow);', '  [bPick, pOk, bOk, bSet, bUn, bRe].forEach(b => { b.disabled = true; b.title = "只读演示：暂不支持修改"; });\n  el.appendChild(srow);')
    html = patch_once(html, 'try { ann = JSON.parse(localStorage.getItem(LS) || "{}") || {}; } catch (e) { ann = {}; }', '// Read-only demo always loads the published snapshot.')
    html = html.replace('try { localStorage.setItem(LS, JSON.stringify(ann)); } catch (e) {}', '// No local annotation writes in the cloud demo.')
    html = patch_once(html, '已连接本地服务器：标注会保存到项目文件', '只读演示：已加载发布时的标注，可播放、步进和同步对比')
    html = patch_once(html, '没连上本地服务器（python3 -I app/serve.py）：标注只存在浏览器里，不能标记时刻', '未能加载发布的标注，请刷新重试；此演示不接受编辑')
    html = html.replace('正在连接本地服务器…', '正在加载演示数据…').replace('31 位选手', str(len(runs)) + ' 位选手')
    # The edit buttons are disabled below; make them look disabled too.
    html = patch_once(html, '</style>', 'button:disabled{opacity:.45;cursor:not-allowed}\n</style>')
    html = html.replace('v.preload = "auto"', 'v.preload = "metadata"')
    html = html.replace('for="speed">速度</label>', 'for="speed">播放速度</label>')
    html = re.sub(r'<li><b>检查出发</b>.*?</li>', '<li><b>检查出发</b>：选择选手后可逐帧检查起点。「放大出发」提供更细的时间轴。本演示暂不保存修改。</li>', html)
    html = re.sub(r'<li><b>📌 标记这一刻</b>.*?</li>', '<li><b>已有时刻</b>：可以查看已发布的标记及对应画面。新标记、编辑与重新搜索暂未开放。</li>', html)
    html = html.replace('这段视频打不开（app/clips/ 里没有这个文件，或服务器没启动）。', '这段视频暂时无法加载，请刷新重试。')
    html = patch_once(html, '<body>', '<body>\n<div style="padding:12px 20px;background:#e8f0ff;color:#153762;font:14px system-ui">只读演示 · ' + ' / '.join(map(str, bibs)) + ' 号选手 · 支持播放、逐帧与同步对比；标注编辑和新时刻搜索暂未开放。 <a href="/findings.html">研究路线报告（含未实现功能）</a></div>')
    html = patch_once(html, 'async function loadServer() {', 'async function getSnapshot(path) { const res = await fetch(path, {cache: "no-store"}); if (!res.ok) throw new Error(res.status); return res.json(); }\nasync function loadServer() {')
    html = html.replace('(await fetch("api/annotations", {cache: "no-store"})).json()', 'getSnapshot("api/annotations")').replace('(await fetch("api/moments", {cache: "no-store"})).json()', 'getSnapshot("api/moments")')
    # A site icon, so browsers do not log a 404 for /favicon.ico on every visit.
    icon = '<head>\n<link rel="icon" href="/favicon.svg" type="image/svg+xml">'
    (public / 'favicon.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#1f5fbf"/>'
                                        '<path d="M9 6c8 3 10 7 5 11s-3 8 9 10" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round"/></svg>\n')
    html = patch_once(html, '<head>', icon)
    (public / 'index.html').write_text(html)
    report = patch_once((ROOT / 'astra_ultra_findings.html').read_text(), '<head>', icon)
    # Keep citations on the web and in-page anchors; workspace references are not deployed.
    report = re.sub(r'<a\b([^>]*?)href="([^\"]+)"([^>]*)>(.*?)</a>',
                    lambda m: m.group(0) if m.group(2).startswith(('https://', 'http://', '#')) else '<span title="本地工作区资料，未随演示发布">' + m.group(4) + '（本地资料）</span>', report, flags=re.S)
    (public / 'findings.html').write_text(report)
    (public / 'robots.txt').write_text('User-agent: *\nDisallow: /\n')

    requests = {}
    def frame(bib, time, width):
        # Match the frontend's toFixed(3), then the local server's frame formula.
        t = float(f'{time:.3f}')
        run = runs[bib]
        k = int((t - run['clip_start']) * FPS + 1e-6)
        if not 1 <= k <= int(run['clip_dur'] * FPS) - 2:
            raise ValueError(f'Invalid thumbnail frame: bib={bib} t={t}')
        key = f'thumbs/b{bib:02d}_{k}_{width}.jpg'
        requests[key] = (bib, k, width)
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
        p = ROOT / 'app' / run['clip']
        if not p.is_file():
            raise FileNotFoundError(p)
        media.append({'key': run['clip'], 'file': str(p.relative_to(ROOT)), 'size': p.stat().st_size, 'content_type': 'video/mp4'})
    ffmpeg = shutil.which('ffmpeg')
    def thumbnail(entry):
        key, (bib, k, width) = entry
        dest = OUT / 'media' / key
        cached = ROOT / 'analysis/cache/thumbs' / Path(key).name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if make_thumbs and not dest.exists():
            if cached.exists():
                shutil.copy2(cached, dest)
            elif ffmpeg:
                subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-ss', f'{(k - 0.5) / FPS:.4f}', '-i', str(ROOT / 'app' / runs[bib]['clip']), '-frames:v', '1', '-vf', f'scale={width}:-2', '-q:v', '5', '-y', str(dest)], check=True, timeout=30)
            else:
                raise RuntimeError('Install ffmpeg to generate uncached thumbnails')
        return {'key': key, 'file': str(dest.relative_to(ROOT)), 'size': dest.stat().st_size if dest.exists() else None, 'content_type': 'image/jpeg'}
    with ThreadPoolExecutor(max_workers=3) as pool:
        media.extend(pool.map(thumbnail, sorted(requests.items())))
    assets = list(p for p in public.rglob('*') if p.is_file())
    if any(p.stat().st_size > 25 * 1024**2 for p in assets):
        raise ValueError('An asset exceeds the Workers 25 MiB limit')
    manifest = {'bibs': bibs, 'mode': 'read-only', 'assets_bytes': sum(p.stat().st_size for p in assets), 'media_bytes': sum(p['size'] or 0 for p in media), 'thumbnail_count': len(requests), 'complete': all(p['size'] for p in media), 'objects': media}
    write_json(OUT / 'manifest.json', manifest)
    print(json.dumps({k: v for k, v in manifest.items() if k != 'objects'}, ensure_ascii=False, indent=2))
    print('Prepared locally. No upload or deployment has taken place.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bibs', default='6,10', help='Comma-separated bibs; include 6')
    parser.add_argument('--thumbnails', action='store_true', help='Copy cached frames or generate missing JPEGs with ffmpeg')
    args = parser.parse_args()
    build(list(dict.fromkeys(int(x) for x in args.bibs.split(','))), args.thumbnails)
