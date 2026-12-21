"""Reconstruct the reproducible offline sample from two pinned source revisions."""
from engine import *
import tempfile
T=1797847200
REFS={'main':'f84efab390dce2cabce3b52880161bb2188c86f3','v7':'c60e691e69a27d45b0c014b729c68c0792fd757e'}

def prepare():
    root=Path(__file__).resolve().parent
    dest=root/'sample'
    if dest.exists():raise SystemExit('sample already exists')
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        base=Path(tmp)/'sample'
        base.mkdir()
        (base/'refs.json').write_text(json.dumps(REFS))
        paths={MAIN:'main',STRUCT:'main'}
        for offset in (0,1,2,3,4,5,6,10,14,18):
            for folder in ['forward/','forward/eth/']:
                paths[folder+'snapshots/'+utc(T-H*offset).strftime('%Y-%m-%dT%H-00Z.json')]='v7'
        for path,ref in paths.items():
            target=base/path
            target.parent.mkdir(exist_ok=True,parents=True)
            target.write_bytes(download(API+'contents/'+path+'?ref='+REFS[ref],True))
        source=Source(T,base)
        for s in PAIRS:source.asset(s)
        base.rename(dest)

if __name__=='__main__':prepare()
