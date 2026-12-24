"""Isolated two-story synthetic comparison, never invoke live pipeline or publish."""
import os,sys,json,math,re,subprocess,hashlib,base64,zipfile,io
from pathlib import Path
import numpy as np
from PIL import ImageDraw
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import padding,rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
ROOT=Path(__file__).resolve().parent
out=Path(os.environ["COMPARISON_ROOT"]).resolve()
assert os.environ.get("INFORMALBUFF_PUBLISHING_ENABLED")=="false"
assert out.is_dir() and not (out/"comparison.enc").exists()
os.environ["V2_FONT_ROOT"]=str(ROOT/"fonts/artifacts")+"/"
os.environ["V2_MAP_DATA"]=str(ROOT/"assets/ne_110m_admin_0_countries.geojson")
sys.path.insert(0,str(ROOT/"approved"))
import voice_runtime as vr
import render_live as rr
assert vr.VOICE=="af_heart"
SOURCE_PIN="332e3e2047199acd05380fb2abd96e44cabc6ec3 + isolated visual-evidence candidate"
# Exact current integrated public-recipient fingerprint, not the legacy default.
fp="632c23b7189c374d22245dbfab2158923803017a58c9c81c7280c3cc522cb73e"
key=serialization.load_pem_public_key(b"""-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAkelFv8eGYHTgZjB7OIzM
xAC2zRuJzQPEO2mmzSs68XkILQCuXOrkHTGg6+dOiK6jJt72x04kGtlfo+XnS+Sc
VMElSr0U+Q2ZS/xtxS4IonTaSoOLCimkMPbyp020UXN5Z2gel9VmICFjLfDAKiz/
JeJA6wHU8iDfzw5T4Ridqwcvqpx8Sq2KmDk8wBXCgeldvZkxpDzrQsCJjp9cLDkI
781uFqo550xrX6+mJVoSV0QxKw0O6KgWb0S1/exd7e4yw5otfT3BqmAIRAc5g1q3
YUWbOo5tenw5uXtKrHpslSUF7TnagKw6NXO1s7nU54St257VmR3R01EzxjD+sRQw
lu5K6wTIS8+rKet50WPWHzBsn47V+weBEO2rDeKb98BpelWtM3AjKGySA7Vj3u8P
451AG383ja+bKHjYtPNoAKgXOjEG2+Cn+3QCeekNV/zNQ/zyoHWHTek7g2JuxUfQ
b746YEsC8KnRH6+2WBRIbjNkuAS0bPVujPKfY5fqFX7nAgMBAAE=
-----END PUBLIC KEY-----
""")
if hashlib.sha256(key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()!=fp:raise RuntimeError("recipient fingerprint mismatch")
if not isinstance(key,rsa.RSAPublicKey) or key.key_size!=3072:raise RuntimeError("exact comparison recipient unavailable")

stories=[
 {"head":"Larkhaven approved a temporary electric ferry trial beginning in April.","category":"TRANSPORT","visual_scene":"transport","long":"Beginning in April at the East Pier terminal, a six month electric ferry trial has won approval from the Larkhaven council. Funded with 4 million credits for this temporary run, the council decision does not grant authorization for permanent passenger ferry service. Before passenger service can begin, an inspection of wheelchair access will be carried out by the harbor board. The transport department will then publish passenger counts after those six months conclude."},
 {"head":"Northmere library reopens its reading room Monday with 6 desks added.","category":"PUBLIC SERVICES","visual_scene":"documents","long":"Doors are set to reopen on Monday at the restored reading room inside Northmere library, where an extra 6 desks will serve local students. That space will remain open during regular library hours. Once the first month concludes, feedback from visitors will be reviewed by the library board."}
]
# Fictional-only reviewed test fixtures, not real source evidence. No URLs are contacted.
for ix,story in enumerate(stories,1):
    sentences=re.split(r"(?<=[.!?])\s+",story["long"])
    story["fact_atoms"]=[{"id":f"synthetic-{ix}-a{i}","claim":sentence,"support_verified":True,"evidence_ids":[f"synthetic-{ix}-e{i}"]} for i,sentence in enumerate(sentences)]
    story["evidence"]=[{"id":f"synthetic-{ix}-e{i}","excerpt":sentence,"url":f"https://example.invalid/synthetic/{ix}/{i}"} for i,sentence in enumerate(sentences)]
    story["facts"]=[{"value":"4 million credits","verified":True,"source_url":"https://example.invalid/synthetic/1/1"}] if ix==1 else [{"value":"6 desks","verified":True,"source_url":"https://example.invalid/synthetic/2/0"}]
# Same actual production story_frame composition. Test-only overrides for honest synthetic labeling, 2-story count, complete sentence subtitles.
def hdr(d,rank,category,date_label,accent):
 rr.text(d,36,31,"INFORMALBUFF",27,"bold",rr.WHITE,320)
 rr.text(d,684,38,"FICTIONAL / REVIEW ONLY",18,"mono",rr.GOLD,320,"ra")
 d.line((36,82,684,82),fill=(104,132,143),width=1)
 rr.text(d,36,97,category,20,"mono",accent,430)
 rr.text(d,684,94,f"{rank:02d}/02",24,"mono",rr.GOLD,130,"ra")
def progress(d,idx,p,source_label,accent):
 d.line((38,1150,682,1150),fill=(91,111,121),width=1)
 rr.text(d,38,1162,"FICTIONAL BENCHMARK  •  NOT FOR PUBLICATION",18,"mono",rr.MUTED,644)
 for j in range(2):
  x=38+j*327
  d.rounded_rectangle((x,1208,x+312,1215),3,fill=(56,73,79))
  if j<idx-1:d.rounded_rectangle((x,1208,x+312,1215),3,fill=accent)
  elif j==idx-1:d.rounded_rectangle((x,1208,x+max(2,int(312*max(.03,p))),1215),3,fill=rr.GOLD)
def captions(d,item,accent):
 d.rectangle((40,930,45,966),fill=accent)
 rr.text(d,58,929,"SYNTHETIC NARRATION",18,"mono",accent,350)
 size=25
 while size>19 and len(rr.wrapped(item["spoken"],"body",size,616))>4:size-=1
 if len(rr.wrapped(item["spoken"],"body",size,616))>4:raise RuntimeError("caption overflow")
 rr.block(d,58,960,item["spoken"],"body",size,rr.WHITE,616,max_lines=4,line_gap=1.10,minsize=size)
rr.header,rr.progress,rr.caption_block=hdr,progress,captions
def draw(rank,sentence,frac):
 item=dict(stories[rank-1],spoken=sentence,publisher="FICTIONAL BENCHMARK",published_label="REVIEW ONLY",map_countries=[])
 im=rr.story_frame(rank,item,frac,{"date_label":"FICTIONAL / REVIEW ONLY"})
 d=ImageDraw.Draw(im)
 rr.text(d,38,1111,"SYNTHETIC  •  ANTIGRAVITY NARRATION / GITHUB RENDER",18,"mono",rr.GOLD,644)
 return im
# No music, no external images, no raw publisher material, no live-source acquisition.
# Render each sentence at same approved speed and genuine source visual framework.
k=vr.init()
fps=rr.FPS;sr=vr.SR
frames=0;audio=[];cover=None;first=None
picture=out/"picture.mp4";voice=out/"voice.wav";normal=out/"normalized.wav";video=out/"Antigravity-synthetic-visual-evidence.mp4"
proc=subprocess.Popen(["ffmpeg","-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgb24","-s",f"{rr.W}x{rr.H}","-r",str(fps),"-i","-","-vf","scale=1080:1920:flags=lanczos","-c:v","libx264","-preset","veryfast","-crf","20","-threads","4","-pix_fmt","yuv420p","-movflags","+faststart",str(picture)],stdin=subprocess.PIPE)
try:
 for rank,story in enumerate(stories,1):
  sentences=re.split(r"(?<=[.!?])\s+",story["long"])
  assert " ".join(sentences)==story["long"]
  for j,sentence in enumerate(sentences):
   pcm=vr.synth(k,sentence,None,speed=.86)
   assert len(pcm)>sr//5 and np.isfinite(pcm).all()
   n=math.ceil((.12+len(pcm)/sr+.17)*fps)
   seg=np.zeros(round(n*sr/fps),np.float32);lead=round(.12*sr);seg[lead:lead+len(pcm)]=pcm;audio.append(seg)
   for i in range(n):
    frac=(j+i/max(1,n-1))/len(sentences)
    im=draw(rank,sentence,frac)
    if i==n//2:
     im.resize((360,640)).save(out/f"qa-{rank}-{j}.jpg",quality=92)
     if cover is None:cover=im
    proc.stdin.write(im.tobytes());frames+=1
 proc.stdin.close()
 assert proc.wait()==0
except BaseException:
 try:proc.kill()
 except Exception:pass
 raise
vr.write(voice,np.concatenate(audio))
# Same target loudness and peak as production render mux.
def ff(*args):return subprocess.run(["ffmpeg","-nostdin","-hide_banner",*map(str,args)],capture_output=True,text=True,check=True)
r=ff("-nostats","-i",voice,"-af","loudnorm=I=-16:TP=-4.0:LRA=8:print_format=json","-f","null","-")
m=json.loads(re.findall(r'\{\s*"input_i".*?\}',r.stderr,re.S)[-1])
af="loudnorm=I=-16:TP=-4.0:LRA=8"+f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,aresample=48000"
ff("-y","-i",voice,"-af",af,"-ar","48000","-ac","2","-c:a","pcm_s16le",normal)
ff("-y","-i",picture,"-i",normal,"-map","0:v","-map","1:a","-c:v","copy","-c:a","aac","-b:a","192k","-movflags","+faststart",video)
ff("-v","error","-i",video,"-f","null","-")
p=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(video)]))
v,a=p["streams"];duration=float(p["format"]["duration"]);assert v["codec_name"]=="h264" and v["width"]==1080 and v["height"]==1920 and v["r_frame_rate"]=="30/1" and int(v["nb_frames"])==frames and a["codec_name"]=="aac" and abs(duration-frames/fps)<.15
def measure():
 r=ff("-nostats","-i",video,"-filter_complex","ebur128=peak=true","-f","null","-")
 return float(re.findall(r"Integrated loudness:\s*I:\s*([-\d.]+)\s*LUFS",r.stderr)[-1]),float(re.findall(r"True peak:\s*Peak:\s*([-\d.]+)\s*dBFS",r.stderr)[-1])
lufs,peak=measure()
print(json.dumps({"stage":"initial_aac_measurement","lufs":lufs,"true_peak_dbfs":peak}),flush=True)
if not (-18<=lufs<=-14 and peak<=-1):
 # Actual AAC measurement can drift from WAV target. Re-normalize the narration-only original,
 # explicitly constrain true peak and use dynamic loudness adjustment, then remux the existing picture.
 ff("-y","-i",voice,"-af","loudnorm=I=-16:TP=-4.0:LRA=8:linear=false,aresample=48000,alimiter=limit=0.631:level=false:latency=true","-ar","48000","-ac","2","-c:a","pcm_s16le",normal)
 ff("-y","-i",picture,"-i",normal,"-map","0:v","-map","1:a","-c:v","copy","-c:a","aac","-b:a","192k","-movflags","+faststart",video)
 lufs,peak=measure()
 print(json.dumps({"stage":"corrected_aac_measurement","lufs":lufs,"true_peak_dbfs":peak}),flush=True)
if not (-18<=lufs<=-14 and peak<=-1):
 # Correct actual measured deviation in dB with a peak ceiling; no claims that a failed output is eligible.
 gain=max(-8,min(8,-16-lufs))
 ff("-y","-i",normal,"-af",f"volume={gain:.2f}dB,alimiter=limit=0.631:level=false:latency=true","-ar","48000","-ac","2","-c:a","pcm_s16le",out/"corrected.wav")
 ff("-y","-i",picture,"-i",out/"corrected.wav","-map","0:v","-map","1:a","-c:v","copy","-c:a","aac","-b:a","192k","-movflags","+faststart",video)
 lufs,peak=measure()
 print(json.dumps({"stage":"final_aac_measurement","lufs":lufs,"true_peak_dbfs":peak}),flush=True)
assert -18<=lufs<=-14 and peak<=-1
ff("-v","error","-i",video,"-f","null","-")
p=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(video)]))
v,a=p["streams"];duration=float(p["format"]["duration"]);assert v["codec_name"]=="h264" and v["width"]==1080 and v["height"]==1920 and v["r_frame_rate"]=="30/1" and int(v["nb_frames"])==frames and a["codec_name"]=="aac" and abs(duration-frames/fps)<.15
# A private synthetic QA contact sheet is encrypted only, never uploaded as plaintext.
from PIL import Image
thumbs=sorted(out.glob("qa-*.jpg"))
sheet=Image.new("RGB",(360*4,640*math.ceil(len(thumbs)/4)),(6,16,24))
for i,t in enumerate(thumbs):sheet.paste(Image.open(t),(360*(i%4),640*(i//4)))
review_sheet=out/"synthetic-contact-sheet.jpg";sheet.save(review_sheet,quality=90)
qa={"schema":"synthetic_comparison_review_v1","model_script":"Gemini Helium via local Antigravity","render":"GitHub Actions actual InformalBuff renderer/story_frame","renderer_source_commit":SOURCE_PIN,"fictional":True,"production_validated":False,"published":False,"music":False,"voice":vr.VOICE,"speed":.86,"story_count":2,"full_decode":True,"frame_count":frames,"duration_sec":round(duration,3),"width":1080,"height":1920,"fps":30,"lufs":lufs,"true_peak_dbfs":peak,"watermark_every_frame":True,"script_sha256":hashlib.sha256("\n".join(x["long"] for x in stories).encode()).hexdigest(),"mp4_sha256":hashlib.sha256(video.read_bytes()).hexdigest()}
meta=out/"review-qa.json";meta.write_text(json.dumps(qa,indent=2))
buf=io.BytesIO()
with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_STORED) as z:
 for f in (video,review_sheet,meta):z.write(f,f.name)
aes=os.urandom(32);nonce=os.urandom(12);wrapped=key.encrypt(aes,padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
cipher=out/"comparison.enc";cipher.write_bytes(b"IBP1"+wrapped+nonce+AESGCM(aes).encrypt(nonce,buf.getvalue(),b"informalbuff-proof-v1"));assert cipher.stat().st_size<200_000_000
print(json.dumps(qa))
