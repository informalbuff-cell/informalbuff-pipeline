from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import subprocess as sp, math
P=Path(__file__).resolve().parent; A=P.parent/'top10-revised'
W,H=1080,1350
black='#0B1118'; white='#F5F6F7'; accent='#66E2D1'; muted='#A3B4C2'; panel='#18232F'
def font(kind,size):
 name={'reg':'Inter_400Regular.ttf','bold':'Inter_700Bold.ttf','cond':'BarlowCondensed_700Bold.ttf'}[kind]
 return ImageFont.truetype('/usr/share/fonts/truetype/artifacts/'+('barlow-condensed/' if kind=='cond' else 'inter/')+name,size)
def txt(d,xy,t,size=40,color=white,kind='reg'):
 d.text(xy,t,font=font(kind,size),fill=color)
def base(n,tag):
 im=Image.new('RGB',(W,H),black); d=ImageDraw.Draw(im)
 d.rectangle((54,56,67,100),fill=accent);txt(d,(86,55),'INFORMAL',38,white,'bold');txt(d,(290,55),'BUFF',38,accent,'bold')
 txt(d,(56,123),'SCIENCE  /  '+tag,25,muted,'bold')
 txt(d,(866,66),f'{n:02d} / 05',25,muted,'bold')
 d.line((56,166,1024,166),fill='#344655',width=2)
 for x in range(5):
  d.rounded_rectangle((56+x*195,1278,230+x*195,1286),radius=4,fill=accent if x<n else '#344655')
 return im,d
def fit_image(im,xy,src):
 x,y,w,h=xy; img=Image.open(src).convert('RGB'); scale=min(w/img.width,h/img.height);img=img.resize((round(img.width*scale),round(img.height*scale)));im.paste(img,(x+(w-img.width)//2,y+(h-img.height)//2))
def video(n,tag,title,subtitle,source,foot,box,src):
 im,d=base(n,tag)
 for k,line in enumerate(title):txt(d,(56,200+k*77),line,73,white,'cond')
 for k,line in enumerate(subtitle):txt(d,(56,378+k*41),line,34,muted,'reg')
 x,y,w,h=box;d.rectangle((x-3,y-3,x+w+3,y+h+3),fill='#344655');d.rectangle((x,y,x+w,y+h),fill=panel)
 txt(d,(56,y+h+24),source,24,accent,'bold')
 for k,line in enumerate(foot):txt(d,(56,y+h+71+k*40),line,33,white,'reg')
 txt(d,(56,1217),'SWIPE FOR THE NEXT DETAIL  →',29,accent,'bold')
 bg=P/f'{n:02d}-layout.png';im.save(bg)
 out=P/f'{n:02d}-{tag.lower().replace(" ","-")}.mp4'
 sp.run(['ffmpeg','-y','-loglevel','error','-loop','1','-i',str(bg),'-i',str(src),'-filter_complex',f'[1:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x18232F,setsar=1[clip];[0:v][clip]overlay={x}:{y}:shortest=1,format=yuv420p[v]','-map','[v]','-an','-t','8','-r','30','-c:v','libx264','-preset','fast','-crf','21','-movflags','+faststart',str(out)],check=True)
 return out
video(1,'THE BREAKTHROUGH',['A TELESCOPE THAT CAN','HIDE A STAR.'],['A new NASA test takes us one step','closer to seeing faint worlds.'],'NASA / FRANCIS REDDY  •  2026 ARCHIVE',['Why blocking starlight is the key','to directly imaging distant planets.'],(56,485,968,544),A/'roman-drone.mp4')
video(2,'THE REAL HARDWARE',['THIS IS THE','STARLIGHT BLOCKER.'],['Roman’s coronagraph is a technology','demonstration inside the telescope.'],'NASA / GODDARD  •  JAN 2025 ARCHIVE',['The hardware shown is real.','The breakthrough was announced Dec 22.'],(56,485,968,544),A/'roman-instrument.mp4')
im,d=base(3,'THE TEST');txt(d,(56,195),'10 MILLION',141,accent,'cond');txt(d,(56,353),'TIMES FAINTER',91,white,'cond')
txt(d,(56,485),'NASA reports Roman’s coronagraph',34,muted);txt(d,(56,528),'achieved its key starlight-blocking goal.',34,muted)
fit_image(im,(56,600,968,460),A/'roman.jpg')
txt(d,(56,1080),'NASA/JPL  •  PUBLISHED CALIBRATION VISUAL',24,accent,'bold')
txt(d,(56,1130),'A technology test, not a planet discovery.',31,white)
txt(d,(56,1217),'NEXT: WHY IT MATTERS  →',29,accent,'bold');im.save(P/'03-the-test.jpg',quality=95)
im,d=base(4,'THE EXPLAINER');txt(d,(56,200),'A STAR CAN OUTSHINE',70,white,'cond');txt(d,(56,278),'ITS PLANET.',70,white,'cond')
txt(d,(56,385),'The trick: block the overwhelming glare.',34,muted)
for i in range(2):
 y=492+i*305;d.rounded_rectangle((56,y,1024,y+275),radius=22,fill=panel)
 txt(d,(82,y+20),['WITHOUT BLOCKING','WITH A CORONAGRAPH'][i],28,accent,'bold')
 cx,cy=260,y+158
 for r in range(92,3,-3):
  c=int(30+(1-r/94)**1.8*200) if i==0 else 31
  if i==0:d.ellipse((cx-r,cy-r,cx+r,cy+r),fill=(c,min(c+12,255),min(c+25,255)))
  else:d.ellipse((cx-r,cy-r,cx+r,cy+r),fill='#202A35')
 d.ellipse((cx-27,cy-27,cx+27,cy+27),fill='#F1F0CE' if i==0 else '#080B10',outline='#52616A',width=2)
 px=420;d.ellipse((px-13,cy-13,px+13,cy+13),fill='#C5B88A' if i else '#465663')
 txt(d,(510,y+106),['Planet lost in glare','Faint planet easier'][i],33,white,'bold')
 txt(d,(510,y+150),['Bright star dominates','to distinguish'][i],30,muted)
txt(d,(56,1112),'ILLUSTRATION  •  NOT OBSERVED DATA',25,accent,'bold')
txt(d,(56,1217),'NEXT: THE BIG PICTURE  →',29,accent,'bold');im.save(P/'04-explainer.jpg',quality=95)
im,d=base(5,'THE TAKEAWAY');txt(d,(56,205),'THE BIGGER',90,white,'cond');txt(d,(56,302),'PICTURE.',90,white,'cond')
txt(d,(56,448),'This is a milestone for better tools',41,white);txt(d,(56,502),'to study worlds beyond our Sun.',41,white)
d.rounded_rectangle((56,630,1024,936),radius=25,fill=panel)
txt(d,(93,676),'WHAT IT DOES NOT MEAN',28,accent,'bold')
txt(d,(93,751),'No new planet was announced.',40,white,'bold')
txt(d,(93,814),'No claim of life beyond Earth.',37,muted)
txt(d,(56,1000),'SAVE THIS EXPLAINER.',62,accent,'cond')
txt(d,(56,1080),'Share with someone who loves space.',35,white)
txt(d,(56,1170),'SOURCE: NASA/JPL  •  DEC 22, 2026',27,muted,'bold');im.save(P/'05-takeaway.jpg',quality=95)
