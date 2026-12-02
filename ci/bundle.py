"""Canonical uncompressed ZIP and its independently pinned verifier."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
from tempfile import TemporaryDirectory, NamedTemporaryFile
from zipfile import ZipFile, ZipInfo, ZIP_STORED

ROOT = Path(__file__).resolve().parents[1]
VERSION = re.compile(r'(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\Z', re.ASCII)
def digest(data):
    return hashlib.sha256(data).hexdigest()

def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=True) + '\n').encode()

def write_atomic(output, data):
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, output)
    finally:
        temp.unlink(missing_ok=True)

def build(output):
    source = ROOT / 'example'
    files = [p for p in sorted(source.rglob('*')) if p.is_file()]
    if any(p.is_symlink() for p in source.rglob('*')):
        raise ValueError('Symbolic link in source')
    fixed = ['.node-version','release.json','package.json','package-lock.json','ci/build.mjs','ci/bundle.py','src/transform.mjs']
    inputs = {name:digest((ROOT/name).read_bytes()) for name in fixed}
    inputs.update({p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in files})
    cfg = json.loads((ROOT/'release.json').read_bytes())
    if not VERSION.fullmatch(cfg['version']): raise ValueError('Invalid release version')
    with TemporaryDirectory() as stage:
        subprocess.run(['node','ci/build.mjs',stage], cwd=ROOT, check=True)
        modules = {p.relative_to(stage).as_posix():p.read_bytes() for p in sorted(Path(stage).rglob('*')) if p.is_file()}
    if cfg['entry'] not in modules: raise ValueError('Missing entry')
    manifest = {'schema':1, 'version':cfg['version'], 'entry':cfg['entry'], 'compatibilityDate':cfg['compatibilityDate'],
        'node':(ROOT/'.node-version').read_text().strip(), 'inputs':inputs,'sourceSha256':digest(canonical(inputs)),
        'modules':{name:digest(data) for name,data in modules.items()}}
    out = io.BytesIO()
    with ZipFile(out, 'w') as archive:
        entries = {'manifest.json':canonical(manifest), **{'modules/'+k:v for k,v in modules.items()}}
        for name,data in sorted(entries.items()):
            info = ZipInfo(name, (2000,1,1,0,0,0))
            info.create_system, info.external_attr = 3, 0o100644 << 16
            archive.writestr(info,data,compress_type=ZIP_STORED)
    data = out.getvalue()
    write_atomic(output,data)
    return manifest, digest(data)

def inspect(data, *, version=None, trusted=None):
    actual = digest(data)
    if trusted is not None and actual != trusted: raise ValueError('Artifact SHA-256 mismatch')
    with ZipFile(io.BytesIO(data)) as archive:
        m = json.loads(archive.read('manifest.json'))
        if m['schema'] != 1 or not VERSION.fullmatch(m['version']): raise ValueError('Invalid manifest')
        if version is not None and m['version'] != version: raise ValueError('Version mismatch')
        if m['sourceSha256'] != digest(canonical(m['inputs'])): raise ValueError('Inconsistent source record')
        names = list(m['modules'])
        if m['entry'] not in names: raise ValueError('Entry absent from manifest')
        for name in names:
            p = PurePosixPath(name)
            if p.is_absolute() or '..' in p.parts or str(p)!=name or '\\' in name or p.suffix not in ('.js','.mjs'):
                raise ValueError('Invalid module path')
        if sorted(archive.namelist()) != sorted(['manifest.json']+['modules/'+n for n in names]):
            raise ValueError('Missing, duplicated or extra ZIP member')
        for name, expected in m['modules'].items():
            if digest(archive.read('modules/'+name)) != expected: raise ValueError('Module SHA-256 mismatch')
    return m,actual

def verify(data, catalog, version):
    record = catalog['versions'][version]
    m, actual = inspect(data, version=version, trusted=record['sha256'])
    if m['sourceSha256'] != record['sourceSha256']: raise ValueError('Source provenance mismatch')
    return m, actual

if __name__ == '__main__':
    args = argparse.ArgumentParser()
    sub = args.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build'); b.add_argument('--out',type=Path,required=True)
    v = sub.add_parser('verify'); v.add_argument('--artifact',type=Path,required=True)
    v.add_argument('--catalog',type=Path,required=True); v.add_argument('--version')
    a = args.parse_args()
    if a.cmd == 'build':
        manifest, sha = build(a.out)
    else:
        version = a.version or json.loads((ROOT/'release.json').read_bytes())['version']
        manifest,sha = verify(a.artifact.read_bytes(),json.loads(a.catalog.read_bytes()),version)
    print(json.dumps({'version':manifest['version'],'sha256':sha,'sourceSha256':manifest['sourceSha256']},sort_keys=True))
