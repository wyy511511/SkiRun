#!/usr/bin/env python3
"""Review the manifest, or upload its objects to local/remote R2 explicitly."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
parser = argparse.ArgumentParser(description=__doc__)
mode = parser.add_mutually_exclusive_group()
mode.add_argument('--local', action='store_true', help='Seed Wrangler local R2 (no cloud upload)')
mode.add_argument('--remote', action='store_true', help='Upload to your authenticated Cloudflare account')
parser.add_argument('--bucket', default='alpine-telemetry-demo-media')
parser.add_argument('--jobs', type=int, default=1, help='Parallel uploads with --remote (default 1)')
parser.add_argument('--prefix', default='', help='Only objects whose key starts with this (e.g. "dh/" for the second data set)')
args = parser.parse_args()
if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,61}[a-z0-9]', args.bucket):
    parser.error('Invalid R2 bucket name')
manifest = json.loads((HERE / '.generated/manifest.json').read_text())
if not manifest['complete']:
    parser.error('Run prepare.py --thumbnails first')
objects = [obj for obj in manifest['objects'] if obj['key'].startswith(args.prefix)]
for obj in objects:
    path = ROOT / obj['file']
    if not path.is_file() or path.stat().st_size != obj['size']:
        parser.error('Missing or changed media; rebuild: ' + obj['file'])
print(f"{len(objects)} objects / {sum(obj['size'] for obj in objects):,} bytes → {args.bucket}")
if not (args.local or args.remote):
    print('Plan only. Use --local to seed a local preview, or --remote to upload to your account.')
else:
    def put(item):
        index, obj = item
        command = ['npx', '--no-install', 'wrangler', 'r2', 'object', 'put', args.bucket + '/' + obj['key'], '--file', str(ROOT / obj['file']), '--content-type', obj['content_type'], '--remote' if args.remote else '--local']
        for attempt in range(3):  # Uploads are idempotent: the same key is simply written again.
            result = subprocess.run(command, cwd=HERE, capture_output=True, text=True)
            if result.returncode == 0:
                print(f"[{index}/{len(objects)}] {obj['key']}", flush=True)
                return
        raise SystemExit(f"Upload failed after 3 attempts: {obj['key']}\n{(result.stdout + result.stderr)[-600:]}")
    # The local simulator is one SQLite store, so only remote uploads run in parallel.
    with ThreadPoolExecutor(max_workers=max(1, args.jobs) if args.remote else 1) as pool:
        list(pool.map(put, enumerate(objects, 1)))
    print('Media upload complete. Worker deployment is a separate step.')
