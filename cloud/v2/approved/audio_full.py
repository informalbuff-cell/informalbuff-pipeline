from voice_runtime import *
import sys
# Revised editorial order: lead with two high-contrast, high-interest verified facts,
# then alternate domestic/public policy and global context. This is a roundup, not a ranked list.
order=[8,1,0,3,2,4,5,6,7,9]
data=json.loads((P/'briefing.json').read_text());items=[data['items'][i] for i in order]
# An honest teaser reveals rather than withholds the actual facts.
hook="NASA blocked starlight ten million-fold. India won by five wickets. Ten headlines in one minute."
outro="That's your evening briefing. Stay curious."
lines=[hook]+[i['spoken'] for i in items]+[outro]
# Regenerate the same user-selected local Kokoro af_heart voice; no paid voice service.
k=init();starts=[];durations=[];voice_parts=[];now=0
speech=[]
for j,l in enumerate(lines):
 lim=5.8 if j==0 else 2.7 if j==len(lines)-1 else 5.0
 a=synth(k,l,lim);lead=.12 if j else .10;tail=.17 if j else .15
 d=math.ceil((lead+len(a)/SR+tail)*30)/30
 starts.append(now);durations.append(d);voice_parts.append((a,lead));speech.append((round(now+lead,3),round(now+lead+len(a)/SR,3)));now+=d
 print('VOICE',j,round(d,3),l,flush=True)
N=round(now*SR);v=np.zeros(N)
for st,(a,offset) in zip(starts,voice_parts):
 x=round((st+offset)*SR);v[x:x+len(a)]+=a
# Preserve approved hybrid clean original tonal score: warm sub-bass, soft pulse,
# right-left mallet, subtle chord movement. No random-noise whooshes or hiss.
music=np.zeros((N,2),np.float64);beat=60/112;chords=[[38,57,62,65,69],[34,53,58,62,65],[41,57,60,65,69],[36,55,60,64,67]]
def hz(m):return 440*2**((m-69)/12)
def add(pos,length,kind,note,amp,pan=0):
 a=round(pos*SR);count=min(round(length*SR),N-a)
 if a<0 or count<=0:return
 z=np.arange(count)/SR;f=hz(note);taper=np.clip((length-z)/.15,0,1)
 if kind=='pad':sig=(np.sin(2*np.pi*f*z)+.28*np.sin(2*np.pi*f*1.002*z+.4)+.19*np.sin(2*np.pi*2*f*z))*(1-np.exp(-z*7))*taper
 elif kind=='pluck':sig=(np.sin(2*np.pi*f*z)+.20*np.sin(2*np.pi*2*f*z)*np.exp(-z*4)+.08*np.sin(2*np.pi*3*f*z))*(1-np.exp(-z*90))*np.exp(-z*4.8)*taper
 elif kind=='bass':sig=(np.sin(2*np.pi*f*z)+.14*np.sin(2*np.pi*2*f*z))*(1-np.exp(-z*36))*np.exp(-z*2.6)*taper
 elif kind=='kick':sig=np.sin(2*np.pi*(48*z+30*(1-np.exp(-z*28))/28))*np.exp(-z*14)*(1-np.exp(-z*160))*taper
 else:sig=(np.sin(2*np.pi*f*z)+.25*np.sin(2*np.pi*1.5*f*z))*np.exp(-z*12)*(1-np.exp(-z*130))*taper
 music[a:a+count,0]+=sig*amp*(1-pan*.33);music[a:a+count,1]+=sig*amp*(1+pan*.33)
for bar in range(math.ceil(now/(beat*4))):
 st=bar*beat*4;c=chords[bar%4]
 for j,n in enumerate(c[1:]):add(st,beat*4+.3,'pad',n,.022,(-1)**j*.7)
 for j in range(4):
  add(st+j*beat,beat*.88,'bass',c[0],.07);add(st+j*beat,.24,'kick',33,.07 if j%2==0 else .045)
  if j%2==1:add(st+j*beat,.18,'tom',49,.022,.25)
 for j,ix in enumerate([1,2,3,2,4,3,2,3]):add(st+j*beat/2,beat*1.2,'pluck',c[ix]+12,.035,(-1)**j*.65)
# Gentle first and last notes; voice remains about 11 dB above the score in speech.
z=np.arange(N)/SR;music*=np.clip(z/.19,0,1)[:,None]*np.clip((now-z)/.65,0,1)[:,None]
chunk=480;env=np.mean(np.abs(np.pad(v,(0,(-N)%chunk))).reshape(-1,chunk),axis=1);smooth=np.interp(np.arange(N),np.arange(len(env))*chunk,np.convolve(env,np.ones(13)/13,'same'));mask=smooth>.025
music*=np.sqrt(np.mean(v[mask]**2))*10**(-10/20)/max(.001,np.sqrt(np.mean(music[mask]**2)));music*=1-.15*np.clip(smooth/.075,0,1)[:,None]
mix=np.column_stack([v,v])+music;mix*=min(1,.89/np.max(abs(mix)))
write(P/'revised-narration.wav',v);write(P/'revised-music.wav',music);write(P/'revised-mix.wav',mix)
ratio=float(20*np.log10(np.sqrt(np.mean(v[mask]**2))/np.sqrt(np.mean(music[mask]**2))))
timing={'voice':VOICE,'total':round(now,6),'starts':starts,'durations':durations,'script':lines,'speech_intervals':speech,'story_order_zero_based':order,'voice_to_music_dB':round(ratio,2),'music':'Original clean tonal score, 112 BPM; no noise effects'}
(P/'revised-timing.json').write_text(json.dumps(timing,indent=2));(P/'revised-brief.json').write_text(json.dumps({'edition':data['edition'],'intro':hook,'items':items,'outro':outro},indent=2,ensure_ascii=False));print('AUDIO_READY',now,ratio,flush=True)
def stamp(x):
 ms=round(x*1000);s,ms=divmod(ms,1000);m,s=divmod(s,60);h,m=divmod(m,60);return f'{h:02}:{m:02}:{s:02},{ms:03}'
(P/'Captions.srt').write_text('\n\n'.join(f'{j+1}\n{stamp(a)} --> {stamp(b)}\n{l}' for j,((a,b),l) in enumerate(zip(speech,lines)))+'\n')
