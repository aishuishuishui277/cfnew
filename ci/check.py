"""Exercise the same build, verify, runtime and rollback paths used by CI."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from bundle import ROOT, build, canonical, digest, inspect, verify, write_atomic, VERSION

def cli(*args, cwd=ROOT, succeed=True):
    p=subprocess.run(list(args),cwd=cwd,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    if (p.returncode == 0) != succeed: raise RuntimeError(p.stdout)
    if succeed and p.stdout.strip(): print(p.stdout.strip(),flush=True)
    return p.stdout

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,default=Path('out'))
    p.add_argument('--catalog',type=Path)
    p.add_argument('--tag')
    a=p.parse_args()
    cfg=json.loads((ROOT/'release.json').read_bytes())
    version=cfg['version']
    if a.tag is not None and (not VERSION.fullmatch(a.tag.removeprefix('v')) or a.tag!='v'+version):
        raise ValueError('Tag must match v<release.json version>')
    with TemporaryDirectory() as temp:
        tmp=Path(temp)
        builds=[]
        for i in range(2):
            path=tmp/f'build-{i}.zip'; t=time.perf_counter()
            cli(sys.executable,'ci/bundle.py','build','--out',str(path)); builds.append(path.read_bytes())
            print(f'clean CLI build {i+1}: {1000*(time.perf_counter()-t):.2f} ms',flush=True)
        if builds[0]!=builds[1]: raise ValueError('Rebuild mismatch')
        data=builds[0]; m,sha=inspect(data,version=version)
        record={'sha256':sha,'sourceSha256':m['sourceSha256']}
        if a.catalog: verify(data,json.loads(a.catalog.read_bytes()),version)
        def smoke(file):
            with TemporaryDirectory() as decoded:
                with ZipFile(file) as z: z.extractall(decoded)
                cli('node','ci/smoke.mjs',decoded)
        smoke(tmp/'build-0.zip')
        # Independently produce a second version for a real active -> prior transition.
        sandbox=tmp/'alternate';sandbox.mkdir()
        for name in m['inputs']:
            dest=sandbox/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,dest)
        (sandbox/'node_modules').symlink_to(ROOT/'node_modules',target_is_directory=True)
        newer=version.split('.');newer[-1]=str(int(newer[-1])+1);other='.'.join(newer)
        other_cfg={**cfg,'version':other};(sandbox/'release.json').write_bytes(canonical(other_cfg))
        store=tmp/'store';store.mkdir()
        oldfile=store/f'worker-v{version}.zip';oldfile.write_bytes(data)
        nextfile=store/f'worker-v{other}.zip'
        cli(sys.executable,'ci/bundle.py','build','--out',str(nextfile),cwd=sandbox)
        newer_data=nextfile.read_bytes();next_m,next_sha=inspect(newer_data,version=other)
        versions={'versions':{version:record,other:{'sha256':next_sha,'sourceSha256':next_m['sourceSha256']}}}
        independent=tmp/'test-catalog.json';independent.write_bytes(canonical(versions))
        active=tmp/'active.zip'
        def rollback(*args,ok=True):
            cli(sys.executable,'ci/rollback.py','--catalog',str(independent),'--store',str(store),'--active',str(active),*args,succeed=ok)
        rollback('--version',other); assert active.read_bytes()==newer_data
        rollback('--version',version); assert active.read_bytes()==data
        smoke(active)
        rollback('--sha256',next_sha);assert active.read_bytes()==newer_data
        for bad in [data[:-1],newer_data]:
            oldfile.write_bytes(bad);rollback('--version',version,ok=False);assert active.read_bytes()==newer_data
        oldfile.unlink();rollback('--version',version,ok=False);assert active.read_bytes()==newer_data
        rollback('--sha256','0'*64,ok=False);assert active.read_bytes()==newer_data
        print('PASS rollback by version and digest; tampered, substituted, missing, unknown refused; prior selection preserved',flush=True)
        # Commit the verified outputs only after all assertions have passed.
        write_atomic(a.out/'worker.zip',data)
        write_atomic(a.out/'SHA256SUMS',f'{sha}  worker.zip\n'.encode())
        write_atomic(a.out/'source.json',canonical({'version':version,'sha256':sha,'sourceSha256':m['sourceSha256'],'inputs':m['inputs'],'node':m['node']}))
        print(f'PASS verified v{version} artifact: {len(data)} bytes sha256={sha}',flush=True)

if __name__=='__main__': main()
