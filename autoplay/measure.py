import psutil as ps,sys,time,win32pdh as pdh,json,statistics
from pathlib import Path
base=Path(__file__).resolve().parent
def grab():
    q=pdh.OpenQuery()
    try:
        c=[pdh.AddCounter(q,p) for p in pdh.ExpandCounterPath(r'\GPU Adapter Memory(*)\Dedicated Usage')]
        pdh.CollectQueryData(q)
        return round(max(pdh.GetFormattedCounterValue(k,pdh.PDH_FMT_LARGE)[1] for k in c)/1048576)
    finally:pdh.CloseQuery(q)
if __name__=='__main__':
    start=time.time()
    procs=[]
    for p in ps.process_iter(['name']):
        if (p.info['name'] or '').lower() in ('javaw.exe','nexus-trainer.exe','rustc.exe','arlo.exe') or p.pid==44828:
            p.cpu_percent();procs.append(p)
    cpu=[];vram=[];mem=[]
    for _ in range(int(sys.argv[2])):
        cpu.append(ps.cpu_percent(1));vram.append(grab());mem.append(round(ps.virtual_memory().available/1048576))
    data=dict(start=start,duration=time.time()-start,median=statistics.median(cpu),peak=max(cpu),vram_peak=max(vram),headroom=9817-max(vram),min_available=min(mem),
       disk_gb=[round(ps.disk_usage(x).free/1e9,1) for x in ('C:/','F:/')])
    for p in procs:
        try:data[p.name()+' '+str(p.pid)]=[round(p.cpu_percent()/ps.cpu_count(),2),round(p.memory_info().rss/1048576)]
        except ps.Error:pass
    print(data)
    (base/(sys.argv[1]+'.json')).write_text(json.dumps(dict(summary=data,cpu=cpu,vram=vram,ram=mem),indent=2))

