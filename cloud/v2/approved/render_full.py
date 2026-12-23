"""Evidence-first revised Top 10. Local renderer; no publishing or paid generation."""
import pathlib as pl,json,math,subprocess as sp,itertools,wave,os
import numpy as np
from PIL import Image,ImageDraw,ImageFont,ImageOps,ImageFilter
from functools import lru_cache
import render_briefing as b
P=pl.Path(__file__).resolve().parent;W,H,FPS=720,1280,30
BG=(4,14,23);WHITE=(246,246,239);M=(171,194,201);GOLD=(255,198,104);TEAL=(113,221,210)
ROOT=os.environ.get('V2_FONT_ROOT', str(pl.Path(__file__).resolve().parent.parent/'fonts'/'artifacts') + '/')
@lru_cache(maxsize=100)
def ft(k,sz):return ImageFont.truetype(ROOT+{'display':'barlow-condensed/BarlowCondensed_700Bold.ttf','body':'inter/Inter_400Regular.ttf','bold':'inter/Inter_700Bold.ttf','mono':'dm-mono/DMMono_400Regular.ttf','serif':'playfair-display/PlayfairDisplay_400Regular.ttf'}[k],sz)
def t(d,x,y,s,sz,k='body',c=WHITE,maxw=625,anchor=None):
 while ft(k,sz).getlength(s)>maxw and sz>12:sz-=1
 d.text((x,y),s,font=ft(k,sz),fill=c,anchor=anchor)
def e(x):x=max(0,min(1,x));return x*x*(3-2*x)
def rr(d,box,r,fill,outline=None,width=1):d.rounded_rectangle(box,radius=r,fill=fill,outline=outline,width=width)
# Temperature/forecast/map color key must not be changed; use ungraded wide inset.
y=np.arange(H);al=np.clip(.88*np.exp(-y/135)+.97*np.clip((y-610)/530,0,1)**1.06,0,.97)
GRAD=Image.new('RGBA',(W,H),BG+(0,));GRAD.putalpha(Image.fromarray(np.tile((al*255).astype(np.uint8)[:,None],(1,W))))
BRIEF=json.loads((P/'revised-brief.json').read_text());T=json.loads((P/'revised-timing.json').read_text());items=BRIEF['items'];order=T['story_order_zero_based'];nframes=[round(x*FPS) for x in T['durations']]
ROMAN=Image.open(P/'roman.jpg').convert('RGB');QA=P/'qa_frames';QA.mkdir(exist_ok=True)

def frame_reader(path,seek,count):
 cmd=['ffmpeg','-v','error','-threads','2','-ss',str(seek),'-i',str(path),'-an','-vf','fps=30,scale=960:540:flags=bicubic','-frames:v',str(count),'-pix_fmt','rgb24','-f','rawvideo','-'];p=sp.Popen(cmd,stdout=sp.PIPE);n=960*540*3;last=None
 try:
  for i in range(count):
   a=bytearray()
   while len(a)<n:
    x=p.stdout.read(n-len(a))
    if not x:break
    a.extend(x)
   if len(a)==n:last=Image.frombytes('RGB',(960,540),bytes(a))
   if last is None:raise RuntimeError(f'No first decoded frame: {path}')
   yield last
 finally:
  p.stdout.close();p.wait()

def still_reader(path,count):
 im=Image.open(path).convert('RGB');return itertools.repeat(im,count)

def source_clip(name,seek,count,fallback=None):
 p=P/name
 if p.exists() and p.stat().st_size>10000:return frame_reader(p,seek,count)
 if fallback:return still_reader(fallback,count)
 raise RuntimeError(f'Missing required rights-checked footage: {p}')

def full(im,wide=False,p=.5):
 if wide:
  # Full image remains unaltered in proof window; blurred back provides cinema depth.
  small=ImageOps.fit(im,(240,426)).filter(ImageFilter.GaussianBlur(10)).resize((W,H),Image.Resampling.BILINEAR)
  back=Image.blend(small,Image.new('RGB',(W,H),BG),.72)
  panel=ImageOps.contain(im,(W,565),Image.Resampling.LANCZOS);back.paste(panel,((W-panel.width)//2,282+(565-panel.height)//2));return back
 # Focus slightly higher than center to leave lower third for typography.
 return ImageOps.fit(im,(W,H),Image.Resampling.BICUBIC,centering=(.50,.43))

def header(d,num,cat,accent=TEAL):
 t(d,35,38,'INFORMALBUFF',25,'bold');t(d,682,43,'23 DEC 2026',18,'mono',M,180,'ra')
 d.line((35,89,685,89),fill=(88,110,122),width=1)
 t(d,36,109,cat,19,'mono',accent,500);t(d,682,108,num,23,'mono',GOLD,130,'ra')

def progress(d,idx,p,source):
 d.line((38,1155,682,1155),fill=(91,111,121),width=1)
 t(d,38,1171,source,16,'mono',M,638)
 for j in range(10):
  x=38+j*65;rr(d,(x,1218,x+55,1225),3,(56,73,79))
  if j<idx-1:rr(d,(x,1218,x+55,1225),3,TEAL)
  elif j==idx-1:rr(d,(x,1218,x+max(2,int(55*p)),1225),3,GOLD)

def tag(d,text1,text2='',wide=False):
 # Source truth label is intentionally larger than the footer, avoids tiny disclaimers.
 h=83 if text2 else 46;rr(d,(34,153,686,153+h),8,(7,23,33))
 t(d,48,164,text1,20,'bold',WHITE,615)
 if text2:t(d,48,198,text2,17,'mono',GOLD if 'NOT' in text2 else M,615)

def footage_frame(im,idx,item,p,kind,tag1,tag2,wide=False,metric=None):
 back=full(im,wide,p);back=Image.alpha_composite(back.convert('RGBA'),GRAD).convert('RGB');d=ImageDraw.Draw(back)
 header(d,f'{idx:02}/10',item['category']);tag(d,tag1,tag2)
 # Alternate visual order: footage drives upper half, the concise editorial conclusion lower half.
 t(d,38,812,item['head'],64,'display',WHITE,645)
 t(d,37,880,metric or item['big'],105,'display',GOLD,650)
 t(d,42,1000,item['unit'],22,'bold',WHITE,640)
 t(d,42,1042,item['sub'],21,'body',M,645)
 progress(d,idx,p,item['source']);return back

def graphic_frame(idx,item,orig,p):
 a=b.ACC[orig];im=b.BGS[orig].copy();d=ImageDraw.Draw(im);header(d,f'{idx:02}/10',item['category'],a)
 # Deliberate alternate compositions; motion belongs to the original evidence diagram.
 metricfirst=orig in (0,4,6)
 offset=int(18*(1-e(p/.08))) if p<.08 else 0
 if metricfirst:
  t(d,40+offset,163,item['big'],115,'display',a,625)
  t(d,43+offset,277,item['unit'],22,'bold',WHITE,635)
  b.HERO[item['visual']](im,d,p,a);d=ImageDraw.Draw(im)
  t(d,38,880,item['head'],67,'display',WHITE,642);t(d,42,962,item['sub'],22,'body',M,645)
 else:
  t(d,38+offset,165,item['head'],68,'display',WHITE,644)
  b.HERO[item['visual']](im,d,p,a);d=ImageDraw.Draw(im)
  t(d,38,871,item['big'],110,'display',a,636);t(d,42,988,item['unit'],23,'bold',WHITE,640);t(d,42,1030,item['sub'],21,'body',M,645)
 # Honest animated progress, no synthetic stats or arbitrary percentage claims.
 t(d,40,1113,'ORIGINAL NEWS INFOGRAPHIC',15,'mono',M,625)
 progress(d,idx,p,item['source']);return im

def opening_frame(im,stage,p):
 wide=stage in (1,2);back=full(im,wide,p);back=Image.alpha_composite(back.convert('RGBA'),GRAD).convert('RGB');d=ImageDraw.Draw(back)
 header(d,'TEASER','EVENING EDITION')
 if stage==0:
  tag(d,'NASA ROMAN TELESCOPE','ARCHIVE • NASA GODDARD, 2026');t(d,36,802,'10M×+',133,'display',GOLD,650);t(d,40,944,'STARLIGHT SUPPRESSION',36,'bold',WHITE,645);t(d,42,1015,'New instrument milestone',25,'body',M,642)
  progress(d,0,0,'NASA/JPL • 22 DEC 2026')
 elif stage==1:
  tag(d,'INDIA–SRI LANKA ARCHIVE • PERTH, 2012','NOT THE 2026 RAJKOT MATCH');t(d,38,804,'5 WICKETS',104,'display',GOLD,645);t(d,43,929,'INDIA WINS T20 OPENER',36,'bold',WHITE,645);progress(d,0,0,'ICC • 23 DEC 2026 | ARCHIVE CC0')
 else:
  tag(d,'NASA SWOT • RELATED MEASURED DATA','SEA SURFACE HEIGHT ANOMALY, NOT A FORECAST');t(d,36,798,'TOP 10',133,'display',WHITE,650);t(d,43,949,'NEWS TODAY',63,'display',GOLD,650);t(d,43,1030,'India + World  •  60-second briefing',24,'body',M,645);progress(d,0,0,'23 DECEMBER 2026 • EVENING EDITION')
 return back

def close_frame(im,p):
 back=full(im);back=Image.alpha_composite(back.convert('RGBA'),GRAD).convert('RGB');back=Image.blend(back,Image.new('RGB',(W,H),BG),.30);d=ImageDraw.Draw(back);header(d,'10/10','EVENING EDITION')
 t(d,35,750,'BRIEFING',101,'display');t(d,35,856,'COMPLETE.',112,'display',GOLD,650);t(d,40,1007,'Stay curious.',46,'serif',WHITE,640);progress(d,10,1,'ALL TEN STORIES • SOURCES IN COMPANION BRIEF');return back

def assets_ready():
 for n in ['roman-drone.mp4','roman-instrument.mp4','cricket-archive.mp4','kelvin.mp4']:
  p=P/n
  if not p.exists() or p.stat().st_size<10000:raise RuntimeError(f'Missing source {p}')

def cover():
 # Source image: first decoded archive frame, no implication of current-event film.
 im=next(frame_reader(P/'roman-drone.mp4',2,1));back=full(im);back=Image.alpha_composite(back.convert('RGBA'),GRAD).convert('RGB');d=ImageDraw.Draw(back)
 t(d,34,43,'INFORMALBUFF',29,'bold');t(d,683,51,'23 DEC 2026',18,'mono',M,190,'ra');d.line((36,99,684,99),fill=(150,187,193),width=1)
 t(d,36,124,'INDIA + WORLD',20,'mono',TEAL)
 rr(d,(36,734,684,1123),15,(5,18,28),outline=(95,125,132),width=2)
 t(d,55,752,'TOP 10 NEWS TODAY',62,'display',WHITE,610)
 t(d,51,813,'10M×+',134,'display',GOLD,610)
 t(d,58,962,'STARLIGHT SUPPRESSION',31,'bold',WHITE,600)
 t(d,58,1030,'INDIA WINS BY 5 WICKETS',24,'bold',TEAL,600)
 t(d,38,1159,'NASA ROMAN • ARCHIVE IMAGE, 2026',17,'mono',M,645)
 back.resize((1080,1920),Image.Resampling.LANCZOS).save(P/'Top10-Thumbnail.jpg',quality=95)

def main():
 assets_ready();cover();out=P/'Top10-Picture.mp4';proc=sp.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r','30','-i','-','-vf','scale=1080:1920:flags=lanczos','-c:v','libx264','-preset','veryfast','-crf','20','-threads','4','-pix_fmt','yuv420p','-movflags','+faststart',str(out)],stdin=sp.PIPE)
 for s,num in enumerate(nframes):
  if s==0:
   # No dead logo intro, lead with concrete proof teaser; timing follows the three clauses.
   a=round(num*.45);q=round(num*.27);l=num-a-q
   for j,(seq,m) in enumerate([(source_clip('roman-drone.mp4',0,a),a),(source_clip('cricket-archive.mp4',4,q),q),(source_clip('kelvin.mp4',2,l),l)]):
    for i,frame in enumerate(seq):
     outim=opening_frame(frame,j,i/max(1,m-1));proc.stdin.write(outim.tobytes())
     if i==m//2:outim.resize((360,640)).save(QA/f'00-hook-{j}.jpg',quality=92)
  elif s==11:
   for i,frame in enumerate(source_clip('roman-drone.mp4',8,num)):
    outim=close_frame(frame,i/max(1,num-1));proc.stdin.write(outim.tobytes())
    if i==num//2:outim.resize((360,640)).save(QA/'11-outro.jpg',quality=92)
  else:
   item=items[s-1];orig=order[s-1]
   if orig==8:
    n1=round(num*.35);n2=round(num*.30);n3=num-n1-n2
    seqs=[(source_clip('roman-drone.mp4',2,n1),n1,'NASA ARCHIVE • 2026','ROMAN TELESCOPE IN GODDARD CLEANROOM',False),(source_clip('roman-instrument.mp4',1,n2),n2,'NASA ARCHIVE • 2025','ROMAN CORONAGRAPH HARDWARE',False),(itertools.repeat(ROMAN,n3),n3,'ACTUAL SCIENTIFIC RESULT','NASA/JPL • DECEMBER 22 REPORT',True)]
    offset=0
    for j,(seq,m,tag1,tag2,wide) in enumerate(seqs):
     for i,frame in enumerate(seq):
      x=(offset+i)/max(1,num-1);outim=footage_frame(frame,s,item,x,'roman',tag1,tag2,wide,'10M×+');proc.stdin.write(outim.tobytes())
      if i==m//2:outim.resize((360,640)).save(QA/f'{s:02}-roman-{j}.jpg',quality=92)
     offset+=m
   elif orig in (1,3):
    if orig==1:name='cricket-archive.mp4';seek=5;tag1='CRICKET ARCHIVE • PERTH 2012';tag2='NOT THE 2026 RAJKOT MATCH';metric='5 WICKETS';kind='cricket'
    else:name='kelvin.mp4';seek=3;tag1='NASA SWOT • MEASURED SEA LEVEL';tag2='SEA HEIGHT ANOMALY • DEC 2 VISUALIZATION';metric='JAN 2027';kind='swot'
    # Climate map shows sea level as supporting context, not forecast or temperature.
    for i,frame in enumerate(source_clip(name,seek,num)):
     x=i/max(1,num-1);outim=footage_frame(frame,s,item,x,kind,tag1,tag2,True,metric);proc.stdin.write(outim.tobytes())
     if i==num//2:outim.resize((360,640)).save(QA/f'{s:02}-{kind}.jpg',quality=92)
   else:
    for i in range(num):
     x=i/max(1,num-1);outim=graphic_frame(s,item,orig,x);proc.stdin.write(outim.tobytes())
     if i==num//2:outim.resize((360,640)).save(QA/f'{s:02}-{item["visual"]}.jpg',quality=92)
  print('SCENE',s,num,flush=True)
 proc.stdin.close();assert proc.wait()==0;print('PICTURE_READY',out.stat().st_size,flush=True)
if __name__=='__main__':main()
