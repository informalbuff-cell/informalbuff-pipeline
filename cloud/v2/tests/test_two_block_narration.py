import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from two_block_narration import partition_verified,block_rejection,combine_blocks,two_block_narration

def fixture():
    return {"rank":1,"head":"Emergency agency warns of flooding","publisher":"Synthetic","verification":{"verified":True},"context_sentences":[
        {"verified":True,"text":"Prolonged rainfall caused the river to rise, and the municipal authorities announced an alert for places beside the river."},
        {"verified":True,"text":"Emergency officials were monitoring the situation and asked people living in low lying areas to review the current notices before travel."},
        {"verified":True,"text":"The city opened an information center to explain services available for people affected by the warning and provide public information."},
        {"verified":True,"text":"Officials said they would update warnings when levels in the river changed and asked travelers to consult official updates."}]}

A="The city issued a flood alert following prolonged rainfall near the river. Emergency staff are monitoring conditions while residents in low areas are urged to consult current warnings before travelling in the area."
B="The public information centre offers residents details about available services during the warning. Authorities will revise their notices as river conditions change, and they advise travellers to check the latest guidance."

def test_partition_requires_disjoint_verified_evidence():
    item=fixture();x,y=partition_verified(item)
    assert {c["text"] for c in x["context_sentences"]}.isdisjoint({c["text"] for c in y["context_sentences"]})
    assert x["head"] and not y["head"]
    item["context_sentences"]=[item["context_sentences"][0]]*4
    assert partition_verified(item) is None

def test_combine_rejects_cross_block_repeat_and_short():
    item=fixture()
    assert combine_blocks(A,A,item)[0]=="cross_block_repeat"
    assert combine_blocks("Too short",B,item)[0]=="length"
    assert combine_blocks(A,B,item)==(None,A+" "+B)

def test_two_block_mock_passes_exact_whole_story_guard():
    class Model:
        def __init__(self):self.n=0
        def complete(self,system,payload,max_tokens,schema):
            if "block" in schema["required"]:
                self.n+=1
                return {"block":A if self.n==1 else B}
            return {"supported":True,"distinct":True}
    result=two_block_narration(Model(),fixture())
    assert result["passed"] and result["blocks_validated"]==2
    assert 62<=len(result["summary"].split())<=75

def test_two_block_rejects_unverified_context_support():
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            return {"block":A} if "block" in schema["required"] else {"supported":False,"distinct":True}
    result=two_block_narration(Model(),fixture())
    assert not result["passed"] and result["blocks_validated"]==0
    assert result["rejection_counts"]=={"unsupported_or_repeated":2}
