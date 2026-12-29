"""Apply or reverse individual hash-checked ARLO batches."""
from pathlib import Path
import hashlib,os,shutil,json,sys
A=Path(__file__).resolve().parent
N=Path('F:/NEXUS')
S=Path.home()/'Documents/ARLO-W1-W11-20261228'
B=A/'rollback'
manifest=json.loads((S/'manifest.json').read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
def replace(src,dest):
    dest.parent.mkdir(exist_ok=True,parents=True)
    t=dest.with_name(dest.name+'.arlo-new')
    shutil.copyfile(src,t);os.replace(t,dest)
def batch(name,entries,reverse=False):
    log=B/(name+'.json')
    if reverse:
        rev=json.loads(log.read_text())
        for dest,old,new in reversed(rev):
            p=Path(dest)
            if sha(p)==old:continue
            if sha(p)!=new:raise RuntimeError('Changed since deployment '+dest)
            if old:replace(B/old,p)
            else:p.unlink()
        return
    if log.exists():raise RuntimeError('Batch already recorded')
    changes=[]
    for src,dest in entries:
        assert src.is_file()
        old,new=sha(dest),sha(src)
        if dest.is_relative_to(N) and (k:=dest.relative_to(N).as_posix()) in manifest:
            assert [old,new]==manifest[k],k
        if old:shutil.copyfile(dest,B/old)
        changes.append([str(dest),old,new])
    log.write_text(json.dumps(changes,indent=2))
    for (src,dest),(_,old,new) in zip(entries,changes):
        if sha(dest)!=old:raise RuntimeError('Concurrent change')
        replace(src,dest)
        assert sha(dest)==new
    print(name,len(changes),'verified')
def files(prefix):return [(S/'overlay'/f,N/f) for f in manifest if f.startswith(prefix)]
groups={
'executive':[(S/'executive'/f,A/'executive'/f) for f in ('executive.py','shared.py','evidence.py','test_exec.py','test_shared.py')],
'sensors':sorted(files(('head/ears/','head/eyes/radar/')),key=lambda pair:'_work.py' not in pair[0].name),
'desktop':files(('desktop/','brain/frontal_cortex/','brain/prefrontal/','head/eyes/media.rs'))+
 [(S/'overlay/desktop/assets'/f,N/'Prototype/Interface/ui'/f) for f in ['centre.js','index.html']]+[(A/'build/release/nexus_logic.dll',N/'Prototype/nexus-logic.dll')],
'trainer':files('brain/src/')+[(A/'build/release/nexus-brain.exe',N/'Prototype/NEXUS-trainer.exe')]}
if __name__=='__main__':
    import psutil
    name=sys.argv[1]
    if name in ('desktop','trainer'):
        target='arlo.exe' if name=='desktop' else 'nexus-trainer.exe'
        if any((p.info['name'] or '').lower()==target for p in psutil.process_iter(['name'])):raise SystemExit('Stop '+target+' cleanly first')
    batch(name,groups[name],'--undo' in sys.argv)

