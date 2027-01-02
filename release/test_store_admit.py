#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Future read-only admission. Disabled config is checked before any API call."""
import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from test_store_gate import *
from test_store_public import verify_signature, validate_public

TRUST=Path("release/test-store-trust.json")
API="https://api.github.com/repos/Izbhle/pdesktop"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None
opener=urllib.request.build_opener(NoRedirect)
def fetch(url, token=None, limit=2_000_000, allow_absent=False):
    headers={"Accept":"application/vnd.github+json","User-Agent":"PDesktop-release-admission"}
    if token: headers["Authorization"]="Bearer "+token
    try:
        with opener.open(urllib.request.Request(url,headers=headers),timeout=15) as result:
            need(result.status==200,"unexpected HTTP response")
            data=result.read(limit+1)
            need(len(data)<=limit,"response exceeds bound")
            return data
    except urllib.error.HTTPError as error:
        if allow_absent and error.code==404: return None
        raise Denied("verified endpoint HTTP "+str(error.code)) from None

def main():
    trust=json.loads(TRUST.read_text())
    require_enabled(trust)  # no reads before actual activation
    need(os.environ.get("GITHUB_EVENT_NAME")=="issue_comment" and os.environ.get("GITHUB_REF")=="refs/heads/main","only trusted main Conversation event")
    kind=os.environ.get("REQUEST_KIND")
    need(kind in ("tag","publication"),"invalid release operation")
    workflow="test-store-tag.yml" if kind=="tag" else "test-store-release.yml"
    token=os.environ["GH_TOKEN"]
    def get(path): return json.loads(fetch(API+path,token))
    repo=get("")
    identity(trust,repo)
    main=get("/branches/main")["commit"]["sha"]
    need(main==os.environ.get("GITHUB_SHA") and main==os.environ.get("GITHUB_WORKFLOW_SHA"),"control source moved")
    need(os.environ.get("GITHUB_ACTOR_ID")=="5260595" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1","only owner first attempt")
    need(os.environ.get("GITHUB_WORKFLOW_REF")==f"Izbhle/pdesktop/.github/workflows/{workflow}@refs/heads/main","wrong workflow identity")
    raw=os.environ["REQUEST_COMMENT_ID"]
    need(re.fullmatch(NUM,raw),"invalid request ID")
    ident=int(raw)
    run_id=int(os.environ["GITHUB_RUN_ID"])
    current=get(f"/actions/runs/{run_id}")
    title=f"PDesktop test {kind} request {ident}"
    need(current.get("id")==run_id and current.get("path")==f".github/workflows/{workflow}" and current.get("event")=="issue_comment" and current.get("head_sha")==main and current.get("head_branch")=="main" and current.get("run_attempt")==1 and current.get("actor",{}).get("id")==5260595 and current.get("display_title")==title,"wrong release run")
    seen=False
    for page in range(1,11):
        history=get(f"/actions/workflows/{workflow}/runs?event=issue_comment&per_page=100&page={page}")
        need(history.get("total_count",1001)<=1000,"release history exceeds bounded reconciliation")
        for run in history["workflow_runs"]:
            if run.get("id")==run_id: seen=True
            elif run.get("display_title")==title: raise Denied("duplicate release request run")
        if len(history["workflow_runs"])<100: break
    need(seen,"current release run absent from history")
    issue=get(f"/issues/{trust['release_issue_number']}")
    comment=get(f"/issues/comments/{ident}")
    admitted=request(trust,repo,issue,comment,ident)  # never print unfiltered issue/comment
    failed_at=recovery_history(trust,repo,get)
    no_conflicting_publication(trust,get,run_id if kind=="publication" else None)
    need(time(admitted["requested_at"])>time(failed_at),"recovery request predates old failure")
    event(trust,json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text()),kind,ident,comment)
    need(admitted["source"]==main,"selected source must equal exact current independently reviewed control main")
    tag_data=fetch(API+"/git/ref/tags/"+admitted["tag"],token,allow_absent=True)
    tag_object=None
    tag_sha=main
    if kind=="tag":
        need(tag_data is None,"tag already exists; never move or overwrite")
    else:
        need(tag_data is not None,"tag-only request must complete first")
        tag=json.loads(tag_data)
        need(tag.get("ref")=="refs/tags/"+admitted["tag"],"tag ref mismatch")
        obj=tag["object"]
        need(obj["type"]=="tag","regular annotated tag required")
        tag_object=obj["sha"]
        annotation=get("/git/tags/"+tag_object)
        obj=annotation["object"]
        need(obj["type"]=="commit","tag is not commit")
        tag_sha=obj["sha"]
        prior_comment=get(f"/issues/comments/{admitted['tag_request']}")
        tag_request=request(trust,repo,issue,prior_comment,admitted["tag_request"])
        tag_run=get(f"/actions/runs/{admitted['tag_run']}")
        jobs=get(f"/actions/runs/{admitted['tag_run']}/jobs?per_page=100")
        need(jobs.get("total_count",101)<=100,"tag-only job inventory exceeds bound")
        tag_history(admitted,tag_request,tag_run,jobs["jobs"],annotation)
    pr=get(f"/pulls/{admitted['pr']}")
    review=get(f"/pulls/{admitted['pr']}/reviews/{admitted['review']}")
    runs={name:get(f"/actions/runs/{admitted[name]}") for name in (*WORKFLOWS,*PR_WORKFLOWS)}
    for key,sha in (("validation",admitted["source"]),("pr_validation",admitted["head"])):
        jobs=get(f"/actions/runs/{admitted[key]}/jobs?per_page=100")
        need(jobs.get("total_count",101)<=100,"validation job inventory exceeds bound")
        for job_name in ("validate-source","verify-initial-absence"):
            need(len([j for j in jobs["jobs"] if j.get("name")==job_name and j.get("conclusion")=="success" and j.get("status")=="completed" and j.get("run_id")==admitted[key] and j.get("head_sha")==sha and j.get("run_attempt")==1])==1,"actual source-validation/readiness job missing")
    relation=get(f"/compare/{admitted['source']}...{main}")["status"]
    metadata=get("/contents/packaging/io.github.izbhle.pdesktop.Dev.metainfo.xml?ref="+admitted["source"])
    version_xml=ET.fromstring(base64.b64decode(metadata["content"])).find("releases/release").attrib["version"]
    tree=lambda sha:get("/git/commits/"+sha)["tree"]["sha"]
    source(admitted,tag_sha,pr,review,relation,runs,version_xml,tree(admitted["head"]),tree(admitted["source"]))
    need([p["sha"] for p in get("/git/commits/"+main)["parents"]]==[FAILED_FIRST["source"],admitted["head"]],"recovery merge does not directly extend failed immutable source")
    cert=Path(trust["public_certificate"])
    with tempfile.TemporaryDirectory() as home:
        validate_public(trust,cert,home)
    url=trust["expected_test_url"]
    data=fetch(url+"release-receipt.json",allow_absent=True)
    signature=fetch(url+"release-receipt.json.sig",allow_absent=True)
    if data is None and signature is None:
        for path in ("","pdesktop-test.flatpakrepo","pdesktop-test.flatpakref","pdesktop-test-public.asc","repo/summary","repo/summary.idx"):
            need(fetch(url+path,allow_absent=True) is None,"existing site/descriptor/repository state requires assessment")
        need(get("/deployments?environment=github-pages&per_page=1")==[],"prior Pages deployment history requires assessment")
        live={"state":"absent"}
    else:
        need(data is not None and signature is not None,"incomplete prior receipt")
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"receipt"; p.write_bytes(data)
            sig=Path(tmp)/"sig"; sig.write_bytes(signature)
            verify_signature(trust,cert,sig,p)
        live={"state":"verified","sha256":hashlib.sha256(data).hexdigest(),"receipt":json.loads(data)}
    prior(admitted,live)
    # First-store preparation only: later retention and prior version updates
    # require the separately assessed source path. Never overwrite an existing store.
    need(live["state"]=="absent","existing store requires assessed update path")
    admitted["control_sha"]=main
    admitted["tag_object"]=tag_object
    admitted["workflow_run_id"]=run_id
    admitted["workflow_attempt"]=1
    admitted["app_ref"]=trust["app_ref"]
    admitted["expected_url"]=url
    admitted["primary_fingerprint"]=trust["primary_fingerprint"]
    admitted["signing_subkey_fingerprint"]=trust["signing_subkey_fingerprint"]
    Path(os.environ["ADMISSION_RECEIPT"]).write_text(json.dumps(admitted,sort_keys=True)+"\n")
    output=Path(os.environ["GITHUB_OUTPUT"])
    with output.open("a") as out:
        for key in ("source","tag","control_sha","request_id"):
            print(f"{key}={admitted[key]}",file=out)
    print("Verified exact owner request, distinct operation, reviewed source, required CI and absent first-store receipt:",kind)

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        # Never echo HTTP payloads, comments, keys, or credentials on failure.
        raise SystemExit("Admission refused: "+(str(exc) if isinstance(exc,Denied) else type(exc).__name__))
