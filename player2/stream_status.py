"""Private local telemetry only. Never forward arbitrary user instructions or OCR strings."""
from pathlib import Path
import time,json
from PIL import Image,ImageDraw
R=Path('F:/ARLO-Lab/player2')
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def active():
    s=read(R/'status.json')
    if s.get('bot')!='ARLO latent player' or s.get('mode')=='stopped' or not 0<=time.time()-s.get('at',0)<10:return None
    return s
def panel(s,F,fit,w,h):
    a=read(R/'learning.json')
    pic=Image.new('RGBA',(w,h));d=ImageDraw.Draw(pic)
    d.rounded_rectangle((14,20,430,274),12,fill=(10,17,26,215))
    def line(y,t,font,size,color):
        f=F(font,size);d.text((30,y),fit(d,t,f,380),color,f)
    line(32,'ARLO   /   SCREEN PLAYER','Bold',18,'#6de2cf')
    line(63,s['goal'],'Head',25,'white')
    line(102,s.get('action',s['mode'])+'   ·   '+s['model'],'Text',17,'#dce7f4')
    line(135,f"{s.get('quests',0)} quests    {s['verified']} gains    {s['deaths']}/10 deaths",'Bold',17,'white')
    line(164,f"{s['steps']} decisions    {s['stalls']} stalls    {s['latency_ms']} ms inference",'Text',16,'#adc3dc')
    line(199,f"Replay {a.get('windows',0)} live + {a.get('archive',0)} archive windows",'Text',16,'#adc3dc')
    line(228,('Candidate ready for test' if a.get('eligible_for_trial') else 'No model change')+f"    ·    cycle {a.get('seq',0)}",'Bold',16,'#ffcd80')
    return pic.tobytes('raw','BGRA')

