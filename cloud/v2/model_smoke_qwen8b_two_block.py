"""One-off official 8B text-only test. No production model switch or private inputs."""
from pathlib import Path
import sys, os, json, time, socket, resource
import quality_model as q
from two_block_narration import two_block_narration

MODEL="Qwen3-8B-Q4_K_M"
SHA="d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785"

def main():
    started=time.monotonic()
    binary=Path(sys.argv[1]).resolve()
    directory=Path(sys.argv[2]).resolve()
    if {name for _,name in socket.if_nameindex()}!={"lo"}:
        raise RuntimeError("offline network namespace required")
    os.environ["LD_LIBRARY_PATH"]=str(binary.parent)
    os.environ["INFORMALBUFF_QWEN_VARIANT"]="official-8b-smoke-only"
    # This registration exists only inside this process, never in the production default.
    q.MODEL_VARIANTS["official-8b-smoke-only"]=(MODEL,{MODEL+".gguf":SHA})
    hard={"rank":1,"head":"Emergency agency issues urgent city flood warning: forecast winds up to 100 km/h","spoken":"Emergency agency issues urgent city flood warning: forecast winds up to 100 km/h","publisher":"Synthetic source","category":"WEATHER","verification":{"verified":True},"visual_scene":"generic","context_sentences":[
      {"verified":True,"text":"The local emergency agency announced a warning after rainfall raised river levels."},
      {"verified":True,"text":"Forecasters said winds may reach 100 km/h, while officials asked residents near the river to watch updates."},
      {"verified":True,"text":"Emergency officials also advised residents not to travel on flooded roads while conditions remain dangerous."},
      {"verified":True,"text":"The agency stated that warnings would be updated as river levels changed, and that residents could consult official updates before travelling."},
      {"verified":True,"text":"The city opened an information center for people who needed details about the flood warning and available public services."},
      {"verified":True,"text":"Officials stressed the wind forecast was not an observed measurement and asked residents to follow announcements from the emergency agency."}]}
    low={"rank":2,"head":"Library announces extended routine opening hours","spoken":"Library announces extended routine opening hours","publisher":"Synthetic source","category":"LOCAL","verification":{"verified":True},"visual_scene":"generic","context_sentences":[{"verified":True,"text":"The library announced routine weekday opening hours. Staff said readers could visit during the updated operating schedule and consult the library website for details. The announcement described ordinary opening arrangements for the regular season. The update did not involve a new public safety policy or emergency. Library services continue under the normal arrangements. Visitors were advised to check hours before making a routine visit."}]}
    def brief(item):return {"hook":item["head"],"items":[item]}
    with q.LocalModel(binary,directory,vision=False) as model:
        counts={}
        screened=q.batch_screen_candidates(model,[hard,low],counts)
        batch={i["rank"] for _,i in screened}=={1}
        print(json.dumps({"batch_screen_passed":batch,"batch_counts":counts}),flush=True)
        cover=q.propose_cover_hook(model,hard)
        print(json.dumps({"cover_hook_passed":cover["passed"],"cover_rejection_codes":cover.get("rejections",[])}),flush=True)
        long=two_block_narration(model,hard)
        summary=long.get("summary","")
        strict=long["passed"] and q.original_summary_rejection(summary,hard,min_words=62) is None
        print(json.dumps({"structured_long_passed":strict,"word_count":len(summary.split()),"rejection_counts":long.get("rejection_counts",{}),"blocks_validated":long.get("blocks_validated",0),"block_word_counts":long.get("block_word_counts",[])}),flush=True)
        fabricated=dict(hard,spoken="Emergency officials confirmed that all roads across the city reopened.")
        negative=q.editorial_review_compact(model,brief(fabricated))
        unsupported_claim_rejected=not negative["passed"] and any(i["code"]=="source_mismatch" for i in negative["issues"])
        numeric_rejected=bool(q.numeric_source_issues({"items":[dict(hard,spoken="Winds may reach 200 km/h.")]}))
        copied=" ".join(" ".join(c["text"] for c in hard["context_sentences"]).split()[:65])
        source_copy_rejected=q.original_summary_rejection(copied,hard,min_words=62)=="source_copy"
        mem=None
        status=Path(f"/proc/{model.proc.pid}/status")
        if status.is_file():
            for line in status.read_text().splitlines():
                if line.startswith("VmHWM:"):mem=int(line.split()[1]);break
        print(json.dumps({"unsupported_claim_rejected":unsupported_claim_rejected,"unsupported_number_rejected":numeric_rejected,"source_copy_rejected":source_copy_rejected,"model_peak_rss_kib":mem}),flush=True)
    passed=bool(batch and cover["passed"] and strict and unsupported_claim_rejected and numeric_rejected and source_copy_rejected)
    print(json.dumps({"model":MODEL,"model_sha256":SHA,"offline":True,"fixture_validation_passed":passed,"elapsed_seconds":round(time.monotonic()-started,3),"production_validated":False}),flush=True)
    if not passed:raise RuntimeError("strict stronger model fixture failed")

if __name__=="__main__":main()
