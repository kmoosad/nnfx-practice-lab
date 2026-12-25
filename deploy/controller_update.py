"""Prepare and validate data for updating controller Python modules."""
import argparse
import base64
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import re

CODE = Path('/opt/nnfx-practice')
MAX_INPUT = 4 * 1024 * 1024
# Strategy bindings, storage migrations, dashboard releases and host installers have their own procedures.
MODULE = re.compile(r'nnfx_practice/[a-z][a-z0-9_]*\.py\Z')
EXCLUDED = {'nnfx_practice/dashboard.py', 'nnfx_practice/serve.py'}
SUFFIXES = {'.py', '.sql', '.json', '.html', '.css'}


def digest(data):
    return sha256(data).hexdigest()


def identity(hashes):
    return digest(json.dumps(hashes, sort_keys=True, separators=(',', ':')).encode())


def hashes(root):
    return {str(p.relative_to(root)): digest(p.read_bytes()) for package in ('nnfx_practice', 'strategies')
            for p in sorted((root / package).rglob('*'))
            if '__pycache__' not in p.parts and p.suffix in SUFFIXES and p.is_file()}


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('Duplicate release field')
    return obj


def request(raw):
    if not 0 < len(raw) <= MAX_INPUT:
        raise ValueError('Invalid controller update size')
    obj = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(obj, dict) or set(obj) != {'base', 'files'} or not isinstance(obj['base'], str) or not re.fullmatch('[a-f0-9]{64}', obj['base']):
        raise ValueError('Expected a controller baseline and files')
    files = obj['files']
    if not isinstance(files, dict) or not files:
        raise ValueError('No controller modules supplied')
    decoded = {}
    for name, data in files.items():
        if not MODULE.fullmatch(name) or name in EXCLUDED:
            raise ValueError('Unexpected controller module path')
        if data is not None and (not isinstance(data, str) or not data.strip() or '\x00' in data):
            raise ValueError('Expected UTF-8 controller Python modules')
        decoded[name] = None if data is None else data.encode('utf-8')
    return obj['base'], decoded


def updated_record(raw, old, updates):
    rows = list(csv.reader(io.StringIO(raw.decode())))
    def fields(content):
        encoded = base64.urlsafe_b64encode(sha256(content).digest()).rstrip(b'=').decode()
        return ['sha256=' + encoded, str(len(content))]

    for name, body in updates.items():
        matches = [r for r in rows if r and r[0] == name]
        if name in old:
            if len(matches) != 1 or matches[0][1:] != fields(old[name]):
                raise ValueError('Installed package record differs for ' + name)
            rows.remove(matches[0])
        elif matches:
            raise ValueError('Unexpected existing package record for ' + name)
        if body is not None:
            rows.append([name, *fields(body)])
    output = io.StringIO(newline='')
    csv.writer(output).writerows(rows)
    return output.getvalue().encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--remove', action='append', default=[], metavar='MODULE', help='explicit module deletion')
    parser.add_argument('modules', nargs='*', help='paths relative to the tested source checkout')
    args = parser.parse_args()
    baseline = hashes(CODE)
    root = Path(__file__).resolve().parents[1]
    files = {}
    for name in args.modules:
        if not MODULE.fullmatch(name) or name in EXCLUDED or name in files:
            parser.error('Expected distinct controller modules')
        data = (root / name).read_bytes()
        compile(data, name, 'exec')
        files[name] = data.decode('utf-8')
    for name in args.remove:
        if name not in baseline or not MODULE.fullmatch(name) or name in EXCLUDED or name in files:
            parser.error('Expected a distinct installed module for removal')
        files[name] = None
    raw = json.dumps({'base': identity(baseline), 'files': files}, ensure_ascii=False).encode()
    request(raw)
    with args.output.open('xb') as handle:
        handle.write(raw)


if __name__ == '__main__':
    main()
