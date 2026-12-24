"""Real, silent and synthetic model smoke test; no feeds, posts, or audio."""
from pathlib import Path
from PIL import Image, ImageDraw
from tempfile import TemporaryDirectory
import json, os, time
import quality_model as q

def main():
    start=time.monotonic()
    brief={"hook":"Synthetic weather and civic briefing.","items":[
      {"rank":1,"head":"City issues a flood warning","spoken":"City issues a flood warning.","publisher":"Synthetic","category":"WEATHER","verification":{"verified":True},"visual_scene":"map_weather"},
      {"rank":2,"head":"Library announces extended hours","spoken":"Library announces extended hours.","publisher":"Synthetic","category":"LOCAL","verification":{"verified":True},"visual_scene":"generic"}]}
    with TemporaryDirectory() as td:
        path=Path(td)/"synthetic.jpg"
        im=Image.new("RGB",(720,1280),"#101b29")
        d=ImageDraw.Draw(im);d.rectangle((42,42,678,1238),outline="#7da4bc",width=3)
        d.text((65,90),"SYNTHETIC WEATHER BRIEF",fill="#ffffff")
        d.text((65,170),"CITY ISSUES A FLOOD WARNING",fill="#ffffff")
        d.line((65,620,650,620),fill="#6ac7e3",width=3)
        d.polygon([(100,730),(220,590),(340,730)],fill="#347f99")
        im.save(path)
        with q.LocalModel(Path(os.environ["INFORMALBUFF_LLAMA_SERVER"]),Path(os.environ["INFORMALBUFF_QWEN_DIR"])) as model:
            e=q.editorial_review_compact(model,brief)
            print(json.dumps({"editorial_valid":True,"editorial_score":e["score"],"editorial_passed":e["passed"]}),flush=True)
            v=q.vision_review(model,[(1,path)],brief)
        # Genuine model outputs; do not confuse smoke response with production quality.
        print(json.dumps({"model":q.MODEL,"editorial_valid":True,"visual_valid":True,"editorial_score":e["score"],"visual_score":v["score"],"visual_passed":v["passed"],"visual_issues":v["issues"],"schema_repairs":v["schema_repairs"],"elapsed_seconds":round(time.monotonic()-start,3),"production_validated":False}))
if __name__=="__main__": main()
