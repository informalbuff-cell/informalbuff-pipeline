"""Retrieve only reviewed official media URLs listed in asset_urls.json, mute original audio,
and create bounded 12-second local excerpts for this dated private fixture."""
import pathlib as pl, subprocess as sp, hashlib,json
P=pl.Path(__file__).resolve().parent
for n,u in json.loads((P/'asset_urls.json').read_text()).items():
 out=P/(n+'.mp4');sp.run(['ffmpeg','-v','error','-y','-rw_timeout','30000000','-threads','2','-i',u,'-t','12','-an','-vf','fps=30,scale=1280:-2','-c:v','libx264','-preset','ultrafast','-crf','23','-threads','2',str(out)],check=True)
 print(n,out.stat().st_size,hashlib.sha256(out.read_bytes()).hexdigest())
