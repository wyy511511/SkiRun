#!/usr/bin/env python3
"""Check a local or deployed read-only demo. Reads only short video ranges."""
import argparse
import json
import urllib.error
import urllib.request

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('url', help='Preview or deployed origin, e.g. https://name.workers.dev')
args = parser.parse_args()
base = args.url.rstrip('/')

def request(path, method='GET', headers=None, body=None):
    # Cloudflare answers the default "Python-urllib" client name with 403 (error 1010), so name this client.
    req = urllib.request.Request(base + path, method=method, headers={'User-Agent': 'alpine-telemetry-smoke/1.0', **(headers or {})}, data=body)
    try:
        response = urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, response.headers, response.read(200_000)

def require(condition, detail):
    if not condition:
        raise SystemExit('FAIL: ' + detail)
    print('PASS: ' + detail)

s, h, body = request('/')
require(s == 200 and b'Alpine race compare' in body, 'read-only homepage')
s, h, body = request('/api/capabilities')
caps = json.loads(body)
require(s == 200 and caps['mode'] == 'read-only' and not caps['annotations']['write'], 'capabilities')
for path in ['/findings.html', '/api/annotations', '/api/moments']:
    require(request(path)[0] == 200, path)
for path in ['/api/annotations', '/api/moments']:
    require(request(path, 'POST', {'Content-Type': 'application/json'}, b'{}')[0] == 405, 'writes denied: ' + path)
for bib in [6, 10]:
    path = f'/clips/sg_bib{bib:02d}.mp4'
    s, h, body = request(path, 'HEAD')
    require(s == 200 and int(h.get('Content-Length', '0')) > 1024 and not body, path + ' HEAD')
    size = int(h['Content-Length'])
    for value, start, end in [('bytes=0-1023', 0, 1023), ('bytes=-1024', size - 1024, size - 1)]:
        s, h, body = request(path, headers={'Range': value})
        require(s == 206 and h.get('Content-Range') == f'bytes {start}-{end}/{size}' and len(body) == 1024, path + ' ' + value)
    s, h, body = request(path, headers={'Range': f'bytes={size}-'})
    require(s == 416 and h.get('Content-Range') == f'bytes */{size}', path + ' invalid range')
print('HTTP smoke checks passed. Still manually verify playback, seeking and synchronization in browsers.')
