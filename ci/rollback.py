"""Load an immutable package from the local version store and atomically select it."""
import argparse
import json
from pathlib import Path
from bundle import verify, write_atomic, VERSION

def restore(catalog, store, active, version=None, sha=None):
    versions = catalog['versions']
    if sha is not None:
        matches = [v for v,entry in versions.items() if entry['sha256'] == sha]
        if len(matches) != 1: raise ValueError('Unknown or ambiguous digest')
        version = matches[0]
    if not isinstance(version,str) or not VERSION.fullmatch(version) or version not in versions:
        raise ValueError('Untrusted version')
    data = (store/('worker-v'+version+'.zip')).read_bytes()
    _, actual = verify(data,catalog,version)
    write_atomic(active,data)
    return version,actual

if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--catalog',type=Path,default=Path('versions.json'))
    p.add_argument('--store',type=Path,default=Path('store'))
    p.add_argument('--active',type=Path,default=Path('local/active.zip'))
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--version');g.add_argument('--sha256')
    a=p.parse_args()
    print(*restore(json.loads(a.catalog.read_bytes()),a.store,a.active,a.version,a.sha256))
