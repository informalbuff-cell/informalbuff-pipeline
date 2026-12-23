from PIL import Image,ImageDraw,ImageFont,ImageOps,ImageFilter
import numpy as np, math, pathlib, json, subprocess, random, os
from functools import lru_cache
P=pathlib.Path(__file__).resolve().parent;W,H=720,1280;FPS=30
WHITE=(239,247,247);MUTED=(150,177,189);GOLD=(250,196,91);TEAL=(87,220,202)
ACC=[(100,221,194),(254,190,81),(118,218,161),(247,128,98),(250,193,91),(107,181,255),(137,214,239),(241,199,114),(137,198,249),(91,221,194)]
FONT=os.environ.get('V2_FONT_ROOT', str(pathlib.Path(__file__).resolve().parent.parent/'fonts'/'artifacts') + '/')
@lru_cache(maxsize=128)
def f(n,sz):names={'display':'barlow-condensed/BarlowCondensed_700Bold.ttf','serif':'bodoni-moda/BodoniModa_400Regular.ttf','mono':'dm-mono/DMMono_400Regular.ttf','regular':'inter/Inter_400Regular.ttf','bold':'inter/Inter_700Bold.ttf'};path=FONT+names[n];return ImageFont.truetype(path,sz)
def text(d,xy,s,sz=24,color=WHITE,kind='regular',anchor=None,maxw=None):
 if maxw:
  while f(kind,sz).getlength(s)>maxw and sz>12:sz-=1
 d.text(xy,s,font=f(kind,sz),fill=color,anchor=anchor)
def line(d,points,fill,width=2):d.line(points,fill=fill,width=width)
def rr(d,box,r=12,fill=None,outline=None,width=1):d.rounded_rectangle(box,radius=r,fill=fill,outline=outline,width=width)
def eas(x):x=max(0,min(1,x));return x*x*(3-2*x)
def mix(a,b,p):return tuple(int(a[i]+(b[i]-a[i])*p) for i in range(3))
def dot(d,x,y,r,c):d.ellipse((int(x-r),int(y-r),int(x+r),int(y+r)),fill=c)
def globe_mask(n,colors):
 y,x=np.mgrid[-1:1:complex(n),-1:1:complex(n)];rad=x*x+y*y;z=np.sqrt(np.clip(1-rad,0,1));mask=(rad<1);g=np.clip(.15+.75*z-.2*x-.18*y,0,1);rgb=(np.array(colors[0])+(np.array(colors[1])-np.array(colors[0]))*g[:,:,None]).astype(np.uint8);return Image.fromarray(np.dstack([rgb,mask.astype(np.uint8)*255]),'RGBA')
def bg(ac,ix):
 y,x=np.mgrid[0:H,0:W];rad=((x-W*.5)/(W*.86))**2+((y-H*.47)/(H*.7))**2;g=np.maximum(0,1-np.sqrt(rad));g=g**1.7;rng=np.random.default_rng(90+ix);grain=rng.normal(0,1.4,(H,W));arr=np.empty((H,W,3),np.uint8)
 for j,b in enumerate((6,13,23)):arr[:,:,j]=np.clip(b+g*(ac[j]*.18)+grain,0,255)
 im=Image.fromarray(arr,'RGB');d=ImageDraw.Draw(im)
 for i in range(25):
  x=(i*117+ix*67)%W;y=(i*227+ix*53)%H
  if 150<y<1010:d.ellipse((x,y,x+2,y+2),fill=(44,65,81))
 return im
BGS=[bg(a,i) for i,a in enumerate(ACC)]
def iso(d,x,y,w,h,depth,c):
 front=c;top=mix(c,WHITE,.27);side=mix(c,(4,12,23),.45)
 d.polygon([(x,y),(x+w,y),(x+w,y+h),(x,y+h)],fill=front)
 d.polygon([(x,y),(x+depth,y-depth*.55),(x+w+depth,y-depth*.55),(x+w,y)],fill=top)
 d.polygon([(x+w,y),(x+w+depth,y-depth*.55),(x+w+depth,y+h-depth*.55),(x+w,y+h)],fill=side)
def source(d,item,num,p):
 # Progress is deliberately not a permanent intrusive headline panel
 line(d,[(42,94),(678,94)],(45,64,81),1)
 text(d,(42,43),"INFORMALBUFF",23,WHITE,'bold')
 text(d,(678,46),"23 DEC 2026 • EVENING",15,MUTED,'mono','ra')
 text(d,(43,115),item['category'],18,ACC[num-1],'mono',maxw=540)
 text(d,(678,113),f"{num:02}/10",22,WHITE,'display','ra')
 # source and chapter count at bottom
 line(d,[(42,1201),(678,1201)],(45,64,81),1)
 text(d,(42,1218),item['source'],15,MUTED,'mono',maxw=400)
 text(d,(678,1218),f"BRIEFING • {num:02}",14,MUTED,'mono','ra')
 for j in range(10):
  x=42+j*64
  d.rounded_rectangle((x,1253,x+53,1259),3,fill=(44,65,79))
  if j<num-1:d.rounded_rectangle((x,1253,x+53,1259),3,fill=mix(ACC[num-1],(9,17,25),.3))
  elif j==num-1:d.rounded_rectangle((x,1253,x+max(1,int(53*p)),1259),3,fill=ACC[num-1])
def hero_head(d,item,a,top=167):
 text(d,(42,top),item['head'],72,WHITE,'display',maxw=638)
def metric(d,item,a,top=872):
 text(d,(42,top),item['big'],115,a,'display',maxw=620)
 text(d,(45,top+117),item['unit'],25,WHITE,'bold',maxw=620)
 text(d,(45,top+157),item['sub'],20,MUTED,'regular',maxw=625)
def hero_health(im,d,p,a):
 # tangible count: 63 neutral tiles + five newly covered in accent, 68 total
 rr(d,(43,342,677,748),20,fill=(8,26,34),outline=(46,86,88),width=2)
 text(d,(65,360),"NATIONAL POLICY",18,MUTED,'mono')
 for j in range(68):
  col=j%10;row=j//10;xx=70+col*57;yy=405+row*44
  c=(49,90,96) if j<63 else (a if p>.26+(j-63)*.07 else (27,53,60))
  rr(d,(xx,yy,xx+42,yy+31),5,fill=c)
 text(d,(65,722),"63 EXISTING",15,MUTED,'mono')
 text(d,(648,722),"+5 ADDED",18,a,'mono','ra')
 # animated cross badge under right exclamation
 dot(d,602,793,38,(25,73,69));rr(d,(580,785,624,801),r=4,fill=a);rr(d,(594,771,610,815),r=4,fill=a)
def hero_cricket(im,d,p,a):
 # stylized cricket ball, pitch stumps and field lighting, not match footage
 for i in range(5):
  y=310+i*74;x=72+i*22;d.ellipse((x,y,648-i*22,y+489-i*56),outline=(35,83,68),width=2)
 d.polygon([(254,436),(491,436),(613,785),(111,785)],fill=(22,62,48),outline=(95,146,106))
 for x in [321,353,385]:
  rr(d,(x,405,x+8,616),4,fill=(195,171,118));dot(d,x+4,405,4,a)
 line(d,[(310,407),(397,407)],(205,180,124),5)
 # original cricket ball with curved seam
 bx=int(470-245*eas(p*1.45));by=int(650-123*math.sin(math.pi*eas(p*1.45)))
 b=globe_mask(140,[(80,20,21),(227,105,83)])
 im.paste(b,(bx-70,by-70),b);d=ImageDraw.Draw(im);d.arc((bx-60,by-56,bx+65,by+53),55,235,fill=(255,225,195),width=3)
 for k in range(7):
  r=.88;ang=(65+k*24)*math.pi/180;x=bx+60*r*math.cos(ang);y=by+52*r*math.sin(ang);dot(d,x,y,2,(245,211,171))
 text(d,(44,819),"ILLUSTRATION / NOT MATCH FOOTAGE",15,MUTED,'mono')
def hero_farm(im,d,p,a):
 # fields in perspective with slowly advancing sensor scan
 for row in range(5):
  for c in range(5):
   x=70+c*112+row*9;y=435+row*69;shade=mix((25,68,53),(86,144,96),((row*3+c*5)%7)/7)
   d.polygon([(x,y),(x+96,y-23),(x+120,y+25),(x+23,y+46)],fill=shade,outline=(123,171,126),width=1)
   for k in range(4):line(d,[(x+10+k*19,y-2-k*4),(x+33+k*19,y+37-k*4)],mix(shade,a,.25))
 # satellite and beam, distinct from real coverage
 sx=360+38*math.sin(p*3.14);sy=326
 for sgn in (-1,1):
  x=sx+sgn*100;d.rounded_rectangle((x-47,sy-37,x+47,sy+35),5,fill=(39,82,133),outline=(137,198,231),width=2)
  for j in range(4):line(d,[(x-46+j*23,sy-36),(x-46+j*23,sy+34)],(96,148,194),1)
 d.rounded_rectangle((sx-49,sy-36,sx+49,sy+37),8,fill=(173,147,86),outline=a,width=3);dot(d,sx,sy+30,15,a)
 for j in range(3):
  h=130+j*54+p*75;line(d,[(sx-18,sy+40),(sx-h*.75,sy+40+h)],mix(a,(9,25,34),.35),2);line(d,[(sx+18,sy+40),(sx+h*.75,sy+40+h)],mix(a,(9,25,34),.35),2)
 text(d,(44,825),"ILLUSTRATIVE SENSOR / FARM GRID",15,MUTED,'mono')
def hero_climate(im,d,p,a):
 # keep actual evidence map legend and colors intact; WMO forecast separately labeled
 if (P/'heat_map02.jpg').exists():mapim=MAP.copy()
 else: mapim=None
 if mapim:
  im.paste(mapim,(71,328));d=ImageDraw.Draw(im);d.rectangle((69,326,651,328+mapim.height+1),outline=(89,121,139),width=2)
  text(d,(71,334+mapim.height),"NASA MUR SST • REGIONAL CONTEXT / 9 DEC",15,MUTED,'mono',maxw=570)
  # not a global forecast; graph only illustrates date, not invented series
  text(d,(71,792),"WMO FORECAST: PEAK NEAR JANUARY",20,a,'bold',maxw=565)
 else:
  for j in range(6):
   pts=[(x,505+j*45+int(25*math.sin(x*.022+p*3+j))) for x in range(45,675,3)];line(d,pts,mix(a,(13,32,53),.2+j*.1),3)
  text(d,(42,808),"SCHEMATIC • NO SIMULATED MEASUREMENTS",15,MUTED,'mono')
def hero_industry(im,d,p,a):
 # variable-height original isometric factories, not a map or exact count
 for j in range(5):
  x=59+j*115;y=622-(j%2)*40;h=[128,203,170,220,140][j]*eas(p*1.8+.12)
  iso(d,x,y-int(h),85,int(h),27,mix((49,87,101),a,.15+j*.07))
  for r in range(int(h//32)):line(d,[(x+13,y-int(h)+18+r*24),(x+69,y-int(h)+18+r*24)],(104,150,158),2)
 for j in range(6):
  x=65+j*107;dot(d,x,738,8,a if p>j*.08 else (48,71,83))
  if j<5:line(d,[(x+10,738),(x+96,738)],(77,104,114),1)
 text(d,(44,809),"ILLUSTRATION / INDUSTRIAL LAND BANK",15,MUTED,'mono')
def hero_ai(im,d,p,a):
 x,y=360,556
 for i in range(16):
  ang=2*math.pi*i/16;rrr=280;mid=145
  points=[(x+math.cos(ang)*mid,y+math.sin(ang)*mid),(x+math.cos(ang)*(mid+57),y+math.sin(ang)*(mid+57)),(x+math.cos(ang+.13)*rrr,y+math.sin(ang+.13)*rrr)]
  line(d,points,(38,81,118),2);dot(d,*points[-1],4,a if (i+int(p*20))%5==0 else (69,121,157))
 rr(d,(203,397,517,711),24,fill=(9,31,55),outline=(82,153,202),width=4)
 rr(d,(230,423,490,685),19,fill=(17,45,73),outline=(110,177,213),width=1)
 text(d,(360,500),"AI",108,a,'display','ma')
 text(d,(360,627),"SECURITY • RESILIENCE",15,WHITE,'mono','ma')
def hero_battery(im,d,p,a):
 # three dimensional battery shape, directional supply chain path 
 for x,z in [(130,.92),(307,1.02),(487,.92)]:
  y=482-int(23*math.sin(p*3+x*.01));w=int(98*z);h=int(245*z)
  rr(d,(x,y,x+w,y+h),20,fill=(44,99,117),outline=(112,186,206),width=3)
  d.ellipse((x,y-16,x+w,y+17),fill=(100,173,188),outline=a,width=2);rr(d,(x+w//3,y-30,x+w*2//3,y-15),5,fill=(168,181,167))
  rr(d,(x+11,y+82,x+w-11,y+h-26),10,fill=mix((31,70,88),a,.18))
  q=eas(p*1.3);rr(d,(x+15,y+h-30-int(q*95),x+w-15,y+h-30),8,fill=mix((49,111,129),a,.35))
 text(d,(100,383),"UK",27,WHITE,'bold');text(d,(620,383),"EU",27,WHITE,'bold','ra')
 line(d,[(152,412),(560,412)],(87,124,157),2);dot(d,152+408*eas(p),412,6,a)
 text(d,(44,803),"ORIGIN REQUIREMENTS • ILLUSTRATION",15,MUTED,'mono')
def hero_aid(im,d,p,a):
 # symbolic relief supplies, not representation of conditions or spending
 for row in range(3):
  for j in range(3-row):
   x=100+j*142+row*64;y=715-row*106;iso(d,x,y-92,112,92,32,mix((124,103,73),a,.20+j*.13))
   line(d,[(x+55,y-90),(x+55,y-2)],(229,199,139),4)
 # open circle showing appeal
 r=96;x=514;y=384;d.arc((x-r,y-r,x+r,y+r),-90,-90+int(342*eas(p*1.5)),fill=a,width=8)
 text(d,(x,y-23),"AID",37,WHITE,'display','ma');text(d,(x,y+25),"APPEAL",16,MUTED,'mono','ma')
 text(d,(43,829),"REQUESTED FUNDING • NOT DISBURSEMENTS",15,MUTED,'mono')
def hero_star(im,d,p,a):
 if ROMAN:
  im.paste(ROMAN,(45,395));d=ImageDraw.Draw(im);d.rectangle((43,393,677,396+ROMAN.height),outline=(91,119,146),width=2)
  text(d,(45,410+ROMAN.height),"ACTUAL CORONAGRAPH IMAGE • NASA/JPL-CALTECH",14,MUTED,'mono',maxw=625)
 else:
  # neutral schematic demonstrates light suppression, not fabricated observation
  for j in range(2):
   x=190+j*340;y=560
   for r in range(125,0,-4):
    c=mix((8,27,47),a,(1-r/125)**2*(.8 if j==0 else .15));dot(d,x,y,r,c)
   dot(d,x,y,24,(3,10,20));d.ellipse((x-124,y-124,x+124,y+124),outline=(48,77,103),width=2)
  text(d,(190,722),"STAR GLARE",17,MUTED,'mono','ma');text(d,(530,722),"SUPPRESSED",17,a,'mono','ma')
  text(d,(45,807),"CONCEPT DIAGRAM / NOT AN OBSERVATION",14,MUTED,'mono')
def hero_hydrogen(im,d,p,a):
 center=(360,545)
 for j in range(5):
  r=72+j*34;d.ellipse((360-r,545-r*.62,360+r,545+r*.62),outline=(35,78,89),width=1)
 for k in range(2):
  cx=360+(k*2-1)*(105+10*math.sin(p*math.pi));cy=545+(k*2-1)*10
  ball=globe_mask(192,[(17,78,95),(111,230,211)])
  im.paste(ball,(int(cx)-96,int(cy)-96),ball);d=ImageDraw.Draw(im);text(d,(cx,cy-32),"H",55,WHITE,'display','ma')
 line(d,[(320,545),(400,545)],(122,221,206),4)
 text(d,(360,754),"H₂ / HYDROGEN",31,a,'bold','ma')
 text(d,(44,813),"CONSULTATION • DRAFT, NOT ADOPTED",15,MUTED,'mono')
HERO={'health':hero_health,'cricket':hero_cricket,'farm':hero_farm,'climate':hero_climate,'industry':hero_industry,'ai':hero_ai,'battery':hero_battery,'aid':hero_aid,'star':hero_star,'hydrogen':hero_hydrogen}
DATA=json.loads((P/'briefing.json').read_text())
MAP=ImageOps.contain(Image.open(P/'heat_map02.jpg').convert('RGB'),(580,427),Image.Resampling.LANCZOS) if (P/'heat_map02.jpg').exists() else None
ROMAN=ImageOps.contain(Image.open(P/'roman.jpg').convert('RGB'),(630,430),Image.Resampling.LANCZOS) if (P/'roman.jpg').exists() else None
def intro(p):
 im=bg((86,211,204),99);d=ImageDraw.Draw(im)
 text(d,(42,45),"INFORMALBUFF",25,WHITE,'bold');text(d,(678,49),"23 DEC 2026",16,MUTED,'mono','ra');line(d,[(42,95),(678,95)],(48,75,89))
 text(d,(43,145),"EVENING BRIEFING",21,TEAL,'mono')
 text(d,(38,202),"TOP 10",164,WHITE,'display',maxw=650)
 text(d,(42,365),"NEWS TODAY",85,GOLD,'display',maxw=640)
 text(d,(45,469),"India + world",25,MUTED,'regular')
 # opening proof teaser: three data badges shift smoothly in
 for j,(n,lab,col) in enumerate([("68","RARE DISEASES",TEAL),("5","WICKET WIN",GOLD),("10M×","STARLIGHT",ACC[8])]):
  y=555+j*165;off=int(180*(1-eas(p*2.5-j*.28)));x=42+off
  rr(d,(x,y,x+635,y+144),15,fill=(15,33,47),outline=(59,86,101))
  text(d,(x+22,y+6),n,88,col,'display');text(d,(x+266,y+45),lab,23,WHITE,'bold',maxw=345)
 text(d,(43,1106),"TEN STORIES. ONE BRIEFING.",29,WHITE,'display')
 line(d,[(43,1201),(677,1201)],(53,80,96));text(d,(43,1220),"CITED HEADLINES • PRIVATE PREVIEW",15,MUTED,'mono')
 return im
def end(p):
 im=bg((92,203,194),42);d=ImageDraw.Draw(im);text(d,(42,60),"INFORMALBUFF",27,WHITE,'bold')
 text(d,(44,277),"BRIEFING",107,WHITE,'display');text(d,(44,390),"COMPLETE.",113,GOLD,'display',maxw=640)
 text(d,(43,536),"10 / 10  •  INDIA + WORLD",24,TEAL,'mono')
 for j in range(10):
  x=43+j*64;rr(d,(x,622,x+53,630),3,fill=ACC[j])
 text(d,(43,712),"Stay curious.",60,WHITE,'display')
 text(d,(45,830),"23 DECEMBER 2026",23,MUTED,'mono');text(d,(45,1000),"Sources supplied with this private preview.",19,MUTED,'regular',maxw=622)
 line(d,[(42,1201),(678,1201)],(45,64,81));text(d,(42,1220),"EVENING EDITION",15,MUTED,'mono')
 return im
def story(k,p):
 item=DATA['items'][k];a=ACC[k];im=BGS[k].copy();d=ImageDraw.Draw(im);source(d,item,k+1,p)
 # Each editorial section uses a distinct composition: metric-first beats alternate with evidence-first beats.
 if k in (0,4,6):
  text(d,(42,164),item['big'],113,a,'display',maxw=610)
  text(d,(45,274),item['unit'],22,WHITE,'bold',maxw=632)
  HERO[item['visual']](im,d,p,a);d=ImageDraw.Draw(im)
  text(d,(42,881),item['head'],66,WHITE,'display',maxw=635)
  text(d,(44,952),item['sub'],23,MUTED,'regular',maxw=628)
 elif k in (3,8):
  text(d,(42,172),item['head'],72,WHITE,'display',maxw=638)
  HERO[item['visual']](im,d,p,a);d=ImageDraw.Draw(im);metric(d,item,a,top=872)
 else:
  hero_head(d,item,a);HERO[item['visual']](im,d,p,a);d=ImageDraw.Draw(im);metric(d,item,a)
 # A rapid intro to each beat: short subtle amber sweep, no white flash or opacity that obscures text.
 if p<.065:
  q=eas(p/.065); d.rectangle((42,151,42+max(2,int(150*q)),155),fill=a)
 return im
def main():
 timing=json.loads((P/'brief_timing.json').read_text());durs=timing['durations'];starts=timing['starts'];total=timing['total'];print('RENDER',round(total,3),durs,flush=True)
 last=P/'04-Top-10-Evening-Briefing.mp4'
 p=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r','30','-i','-','-i',str(P/'brief_mix.wav'),'-vf','scale=1080:1920:flags=lanczos','-c:v','libx264','-threads','4','-preset','veryfast','-crf','19','-pix_fmt','yuv420p','-af','loudnorm=I=-15:TP=-1.7:LRA=8','-ar','48000','-c:a','aac','-b:a','192k','-movflags','+faststart','-shortest',str(last)],stdin=subprocess.PIPE)
 for i,dur in enumerate(durs):
  frames=round(dur*30)
  for j in range(frames):
   q=j/max(1,frames-1);im=intro(q) if i==0 else end(q) if i==11 else story(i-1,q)
   if j==frames//2:im.save(P/f'brief-QA-{i:02}.jpg',quality=93)
   p.stdin.write(im.tobytes())
  print('RENDERED',i,frames,flush=True)
 p.stdin.close();assert p.wait()==0;print('OUTPUT',last,last.stat().st_size,flush=True)
if __name__=='__main__':main()
