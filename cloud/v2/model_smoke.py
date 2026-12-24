"""Real, silent synthetic model smoke. No feeds, posts, or audio."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from tempfile import TemporaryDirectory
import json, os, time
import quality_model as q

def main():
    start=time.monotonic()
    hard={"rank":1,"head":"Emergency agency issues urgent city flood warning: forecast winds up to 100 km/h","spoken":"Emergency agency issues urgent city flood warning: forecast winds up to 100 km/h","publisher":"Synthetic source","category":"WEATHER","verification":{"verified":True},"visual_scene":"generic","context_sentences":[
      {"verified":True,"text":"The local emergency agency announced a warning after rainfall raised river levels."},
      {"verified":True,"text":"Forecasters said winds may reach 100 km/h, while officials asked residents near the river to watch updates."},
      {"verified":True,"text":"Emergency officials also advised residents not to travel on flooded roads while conditions remain dangerous."},
      {"verified":True,"text":"The agency stated that warnings would be updated as river levels changed, and that residents could consult official updates before travelling."},
      {"verified":True,"text":"The city opened an information center for people who needed details about the flood warning and available public services."},
      {"verified":True,"text":"Officials stressed the wind forecast was not an observed measurement and asked residents to follow announcements from the emergency agency."}]}
    low={"rank":2,"head":"Library announces extended routine opening hours","spoken":"Library announces extended routine opening hours","publisher":"Synthetic source","category":"LOCAL","verification":{"verified":True},"visual_scene":"generic","context_sentences":[{"verified":True,"text":"The library announced routine weekday opening hours. Staff said readers could visit during the updated operating schedule and consult the library website for details. The announcement described ordinary opening arrangements for the regular season. The update did not involve a new public safety policy or emergency. Library services continue under the normal arrangements. Visitors were advised to check hours before making a routine visit."}]}
    def brief(item):
        return {"hook":item["head"],"items":[item]}
    with TemporaryDirectory() as td:
        path=Path(td)/"synthetic.jpg"
        bad=Path(td)/"synthetic-overlap.jpg"
        im=Image.new("RGB",(720,1280),"#101b29")
        d=ImageDraw.Draw(im)
        fonts=Path(__file__).resolve().parent/"fonts"/"artifacts"
        bold=lambda n:ImageFont.truetype(str(fonts/"barlow-condensed/BarlowCondensed_700Bold.ttf"),n)
        body=lambda n:ImageFont.truetype(str(fonts/"inter/Inter_400Regular.ttf"),n)
        d.text((42,40),"SYNTHETIC WEATHER BRIEF",font=body(24),fill="#9bd8d8")
        d.line((42,82,678,82),fill="#69939e",width=2)
        d.text((42,125),"URGENT CITY",font=bold(74),fill="#ffffff")
        d.text((42,212),"FLOOD WARNING",font=bold(74),fill="#ffffff")
        d.rounded_rectangle((42,355,678,780),radius=20,fill="#1b3a4c",outline="#6799a8",width=2)
        d.text((76,390),"FORECAST",font=body(28),fill="#9bd8d8")
        d.text((76,465),"100 km/h",font=bold(112),fill="#ffce68")
        d.text((76,610),"Maximum forecast winds",font=body(29),fill="#ffffff")
        d.text((76,670),"Illustrative source card",font=body(24),fill="#9bd8d8")
        d.text((42,846),"Emergency agency issues urgent",font=body(31),fill="#ffffff")
        d.text((42,892),"city flood warning.",font=body(31),fill="#ffffff")
        d.text((42,1120),"SYNTHETIC SOURCE  •  NO EVENT FOOTAGE",font=body(22),fill="#9bd8d8")
        im.save(path)
        # Known bad output: overlapping headline text.
        d.text((45,145),"CLIPPED / OVERLAP",font=bold(90),fill="#ffdd00")
        d.text((72,177),"TEXT COLLISION",font=bold(90),fill="#ffffff")
        im.save(bad)
        binary=Path(os.environ["INFORMALBUFF_LLAMA_SERVER"])
        directory=Path(os.environ["INFORMALBUFF_QWEN_DIR"])
        with q.LocalModel(binary,directory,vision=False) as model:
            positive=q.editorial_review_compact(model,brief(hard))
            negative=q.editorial_review_compact(model,brief(low))
            counts={}
            screened=q.batch_screen_candidates(model,[hard,low],counts)
            batch_pass={i["rank"] for _,i in screened}=={1}
            print(json.dumps({"batch_screen_passed":batch_pass,"batch_counts":counts}),flush=True)
            hook=q.propose_cover_hook(model,hard)
            print(json.dumps({"cover_hook_passed":hook["passed"],"cover_rejection_codes":hook.get("rejections",[])}),flush=True)
            structured=q.paraphrase_long(model,brief(hard),min_words=62)
            print(json.dumps({"structured_long_passed":structured["passed"],"word_count":len(structured.get("summaries",{}).get(1,"").split()),"rejection_counts":structured.get("rejection_counts",{})}),flush=True)
            paraphrase=q.paraphrase_long(model,brief(hard))
            print(json.dumps({"original_paraphrase_passed":paraphrase["passed"],"score":paraphrase["score"],"issues":paraphrase["issues"]}),flush=True)
        print(json.dumps({"editorial_positive_score":positive["score"],"editorial_positive_passed":positive["passed"],"editorial_low_value_score":negative["score"],"editorial_low_value_passed":negative["passed"]}),flush=True)
        with q.LocalModel(binary,directory,vision=True) as model:
            v=q.vision_review(model,[(1,path)],brief(hard))
            print(json.dumps({"visual_valid":True,"visual_score":v["score"],"visual_passed":v["passed"],"visual_issues":v["issues"],"schema_repairs":v["schema_repairs"]}),flush=True)
            neg=q.vision_review(model,[(1,bad)],brief(hard))
            print(json.dumps({"negative_visual_score":neg["score"],"negative_visual_passed":neg["passed"],"negative_issues":neg["issues"]}),flush=True)
        passed=bool(batch_pass and structured["passed"] and hook["passed"] and paraphrase["passed"] and positive["passed"] and positive["score"]>negative["score"] and not negative["passed"] and v["passed"] and not neg["passed"] and v["score"]>neg["score"])
        print(json.dumps({"model":q.model_info()[0],"fixture_validation_passed":passed,"elapsed_seconds":round(time.monotonic()-start,3),"production_validated":False}),flush=True)
        if not passed:raise RuntimeError("fixture quality discrimination failed")
if __name__=="__main__":main()
