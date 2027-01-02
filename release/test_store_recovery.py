#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only, one-shot recovery of the exact accepted v0.1.1 artifact."""
import json, os, re, hashlib, zipfile, tarfile, stat, tempfile, shutil
import urllib.request, urllib.error
from pathlib import Path, PurePosixPath
from test_store_admit import API, fetch, opener
from test_store_gate import *
from test_store_artifact import inventory, digest, extract, validate_shape, MAX_BYTES
from test_store_public import verify_signature
P=json.loads(Path("release/deployment-recovery.json").read_text())
T=json.loads(Path("release/test-store-trust.json").read_text())
def get(path):
    return json.loads(fetch(API+path,os.environ["GH_TOKEN"]))
def prior_state(exclude=None):
    require_enabled(T)
    identity(T,get(""))
    need(P["enabled"] is True and P["control_pr"]==25 and P["control_issue_id"]==7441821814,"wrong recovery control")
    old=get("/git/ref/tags/v0.1.1")
    need(old["object"]=={**old["object"],"type":"tag","sha":P["tag_object"]},"tag object mismatch")
    tag=get("/git/tags/"+P["tag_object"])
    need(tag["tag"]==P["tag"] and tag["object"]["sha"]==P["source"] and tag["object"]["type"]=="commit","tag peel mismatch")
    run=get(f"/actions/runs/{P['publication_run']}")
    need(run["head_sha"]==P["source"] and run["head_branch"]=="main" and run["event"]=="issue_comment" and run["path"]==".github/workflows/test-store-release.yml" and run["run_attempt"]==1 and run["status"]=="completed" and run["conclusion"]=="failure" and run["actor"]["id"]==5260595 and run["repository"]["id"]==1520474093 and run["head_repository"]["id"]==1520474093 and run["display_title"]==f"PDesktop test publication request {P['publication_request']}","prior accepted run mismatch")
    old_issue=get("/issues/23")
    admitted=request(T,get(""),old_issue,get(f"/issues/comments/{P['publication_request']}"),P["publication_request"])
    need(admitted["source"]==P["source"] and admitted["kind"]=="publication" and admitted["tag"]==P["tag"],"prior owner request mismatch")
    stages={"admit":(164833476519,"success"),"build":(164833570061,"success"),"sign":(164834190096,"success"),"test":(164834386917,"success"),"revalidate":(164835074656,"success"),"deploy":(164835196993,"failure"),"live":(164835230608,"skipped")}
    jobs=get(f"/actions/runs/{P['publication_run']}/jobs?per_page=100")
    need(jobs["total_count"]==len(stages) and len(jobs["jobs"])==len(stages),"prior job inventory mismatch")
    for j in jobs["jobs"]:
        need(j["name"] in stages and (j["id"],j["conclusion"])==stages[j["name"]] and j["head_sha"]==P["source"] and j["run_attempt"]==1 and j["run_id"]==P["publication_run"] and j["status"]=="completed","prior job mismatch")
    deployments=get("/deployments?environment=github-pages&per_page=100")
    need(len(deployments)==1 and deployments[0]["id"]==P["failed_deployment"] and deployments[0]["sha"]==P["source"] and deployments[0]["ref"]=="main","unexpected Pages deployment")
    statuses=get(f"/deployments/{P['failed_deployment']}/statuses?per_page=100")
    need(len(statuses)==2 and [(s["id"],s["state"]) for s in statuses]==[(P["failed_status"],"failure"),(P["progress_status"],"in_progress")],"unexpected deployment status")
    need(get("/releases?per_page=1")==[],"unexpected GitHub release")
    for path in ("","pdesktop-test.flatpakrepo","pdesktop-test.flatpakref","pdesktop-test-public.asc","repo/summary","repo/summary.idx","release-receipt.json","release-receipt.json.sig"):
        need(fetch(T["expected_test_url"]+path,allow_absent=True) is None,"live state exists")
    no_conflicting_publication(T,get)
    for ident,pin in P["artifacts"].items():
        a=get("/actions/artifacts/"+ident)
        need(str(a["id"])==ident and a["workflow_run"]["id"]==P["publication_run"] and a["workflow_run"]["head_sha"]==P["source"] and a["name"]==pin["name"] and a["digest"]=="sha256:"+pin["sha256"] and a["expires_at"]==pin["expires"] and not a["expired"] and time(a["expires_at"])>dt.datetime.now(dt.timezone.utc),"artifact identity/expiry mismatch")
    # A previous control-only merge never obtained readiness. Keep its
    # exact identity and failed required-main validation distinct from app.
    previous=get("/pulls/24")
    need(previous["merged"] is True and previous["merge_commit_sha"]==P["previous_control"] and previous["head"]["sha"]==P["previous_control_head"] and previous["user"]["id"]==5260595 and previous["base"]["repo"]["id"]==1520474093 and previous["head"]["repo"]["id"]==1520474093,"previous control identity differs")
    previous_commit=get("/git/commits/"+P["previous_control"])
    need([p["sha"] for p in previous_commit["parents"]]==[P["source"],P["previous_control_head"]] and previous_commit["tree"]["sha"]==get("/git/commits/"+P["previous_control_head"])["tree"]["sha"],"previous control lineage differs")
    previous_review=get(f"/pulls/24/reviews/{P['previous_control_review']}")
    need(previous_review["commit_id"]==P["previous_control_head"] and previous_review["body"]=="PDesktop independent verdict: APPROVE\nHead: "+P["previous_control_head"] and previous_review["user"]["id"]==5260595 and previous_review["state"] in ("COMMENTED","APPROVED"),"previous control review differs")
    previous_validation=get(f"/actions/runs/{P['previous_control_validation']}")
    need(previous_validation["head_sha"]==P["previous_control"] and previous_validation["run_attempt"]==1 and previous_validation["status"]=="completed" and previous_validation["conclusion"]=="failure" and previous_validation["event"]=="push" and previous_validation["path"]==".github/workflows/test-store-validation.yml","previous control readiness status differs")
    previous_jobs=get(f"/actions/runs/{P['previous_control_validation']}/jobs?per_page=100")
    expected_previous={"validate-source":(164861451789,"success"),"verify-deployment-recovery":(164861451967,"success"),"verify-initial-absence":(164861452021,"failure")}
    need(previous_jobs["total_count"]==3 and len(previous_jobs["jobs"])==3 and {j["name"] for j in previous_jobs["jobs"]}==set(expected_previous),"previous validation job inventory differs")
    for j in previous_jobs["jobs"]:
        need((j["id"],j["conclusion"])==expected_previous[j["name"]] and j["head_sha"]==P["previous_control"] and j["run_id"]==P["previous_control_validation"] and j["run_attempt"]==1 and j["status"]=="completed","previous readiness stage differs")
    print("Exact previous control failed readiness stage; immutable application lineage preserved.")
    print("Exact prior accepted run, one failed environment deployment, three unexpired artifacts and eight HTTPS404 verified.")
    return admitted
def download(ident,root,expected_name,pin=None):
    # The artifact REST endpoint returns a short-lived signed HTTPS redirect.
    # Do not forward the GitHub token to that host; verify full ZIP SHA-256
    # before opening, rather than accepting a download action digest warning.
    pin=pin or P["artifacts"][str(ident)]
    req=urllib.request.Request(API+f"/actions/artifacts/{ident}/zip",headers={"Authorization":"Bearer "+os.environ["GH_TOKEN"],"User-Agent":"PDesktop-recovery","Accept":"application/vnd.github+json"})
    try:
        opener.open(req,timeout=30)
        raise Denied("artifact redirect required")
    except urllib.error.HTTPError as e:
        need(e.code==302,"artifact download refused")
        url=e.headers["Location"]
    need(url.startswith("https://"),"insecure artifact redirect")
    z=root/(str(ident)+".zip")
    with opener.open(url,timeout=60) as response,z.open("xb") as out:
        need(response.status==200 and response.geturl().startswith("https://"),"insecure artifact response")
        data=response.read(MAX_BYTES+1)
        need(len(data)<=MAX_BYTES,"artifact exceeds bound")
        out.write(data)
    need(digest(z)==pin["sha256"],"artifact ZIP digest mismatch")
    target=root/expected_name
    with zipfile.ZipFile(z) as archive:
        members=archive.infolist()
        need(len(members)==1 and members[0].filename==expected_name and not members[0].is_dir() and not stat.S_ISLNK(members[0].external_attr>>16) and members[0].file_size<=MAX_BYTES,"unexpected artifact ZIP member")
        with archive.open(members[0]) as src,target.open("xb") as dst: shutil.copyfileobj(src,dst)
    return target
def unpack_pages(tar,root):
    root.mkdir()
    seen=set();total=0
    with tarfile.open(tar,"r:*") as archive:
        for m in archive:
            path=PurePosixPath(m.name)
            need(not path.is_absolute() and ".." not in path.parts,"unsafe Pages member")
            if not path.parts:
                need(m.isdir(),"unexpected root file")
                continue
            name=path.as_posix()
            need(name not in seen and (m.isfile() or m.isdir()),"duplicate or nonregular Pages member")
            seen.add(name);total+=m.size
            need(total<=MAX_BYTES,"Pages artifact exceeds bound")
            dest=root/path
            if m.isdir(): dest.mkdir(parents=True,exist_ok=True)
            else:
                dest.parent.mkdir(parents=True,exist_ok=True)
                with archive.extractfile(m) as src,dest.open("xb") as dst: shutil.copyfileobj(src,dst)
    return inventory(root)
def verify_artifacts(root,admitted):
    signed=download(18435589435,root,"signed.tar.gz")
    adm=download(18435743887,root,"admission.json")
    original=download(18436497790,root,"artifact.tar")
    site=root/"site"
    listing=extract(signed,site,P["signed_inner_digest"])
    receipt=json.loads((site/"release-receipt.json").read_text())
    need(json.loads(adm.read_text())=={**admitted,**{k:receipt[k] for k in ("control_sha","tag_object","workflow_run_id","workflow_attempt","app_ref","expected_url","primary_fingerprint","signing_subkey_fingerprint")}},"admission differs")
    prior=json.loads(adm.read_text())
    need(all(receipt.get(k)==v for k,v in prior.items()) and receipt["source"]==P["source"] and receipt["tag"]==P["tag"] and receipt["tag_object"]==P["tag_object"] and receipt["workflow_run_id"]==P["publication_run"] and receipt["commit"]==P["app_commit"] and receipt["app_ref"]==T["app_ref"],"signed receipt scope differs")
    need((site/"pdesktop-test-public.asc").read_bytes()==Path(T["public_certificate"]).read_bytes(),"certificate mismatch")
    verify_signature(T,Path(T["public_certificate"]),site/"release-receipt.json.sig",site/"release-receipt.json")
    need(receipt["files"]==inventory(site,("release-receipt.json","release-receipt.json.sig")) and validate_shape(site,"site")==P["app_commit"] and receipt["payload_digest"]==digest(site/"payload.json"),"signed site mismatch")
    pages=unpack_pages(original,root/"pages")
    need(all(k in listing and listing[k]==v for k,v in pages.items()),"unexpected/different prior Pages bytes")
    missing=set(listing)-set(pages)
    need(missing<= {".nojekyll"},"unexpected prior Pages omission")
    output=root/"validated.tar"
    if not missing: shutil.copyfile(original,output)
    else:
        with tarfile.open(output,"w",dereference=True) as tar:
            for name in sorted(listing): tar.add(site/name,arcname=name,recursive=False)
    need(unpack_pages(output,root/"validated")==listing,"repacked Pages inventory mismatch")
    print("Verified original signed site and Pages artifact; packaging omissions:",sorted(missing))
    return digest(output),digest(site/"release-receipt.json"),digest(site/"release-receipt.json.sig")

def control_request():
    need(os.environ.get("GITHUB_EVENT_NAME")=="issue_comment" and os.environ.get("GITHUB_REF")=="refs/heads/main" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1" and os.environ.get("GITHUB_ACTOR_ID")=="5260595","wrong recovery event")
    sha=get("/branches/main")["commit"]["sha"]
    need(sha==os.environ.get("GITHUB_SHA")==os.environ.get("GITHUB_WORKFLOW_SHA") and os.environ.get("GITHUB_WORKFLOW_REF")=="Izbhle/pdesktop/.github/workflows/test-store-recovery.yml@refs/heads/main","wrong current control")
    ident=int(os.environ["REQUEST_COMMENT_ID"]); run_id=int(os.environ["GITHUB_RUN_ID"])
    need(positive(ident) and positive(run_id),"invalid recovery request/run ID")
    c=get(f"/issues/comments/{ident}"); issue=get("/issues/25")
    need(issue["id"]==P["control_issue_id"] and issue["number"]==25 and issue["state"]=="closed" and actor(T,issue["user"]) and issue["pull_request"]["merged_at"] and c["id"]==ident and c["issue_url"]==issue["url"] and actor(T,c["user"]) and c["author_association"]=="OWNER" and c["created_at"]==c["updated_at"] and issue["url"]==API+"/issues/25" and issue["pull_request"]["url"]==API+"/pulls/25" and time(issue["pull_request"]["merged_at"])<=time(c["created_at"]),"wrong recovery comment")
    event=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    need(event["action"]=="created" and actor(T,event["sender"]) and event["issue"]["id"]==P["control_issue_id"] and event["repository"]["id"]==1520474093 and all(event["comment"][k]==c[k] for k in ("id","body","issue_url","created_at","updated_at")),"event/server mismatch")
    pattern=r"PDesktop test deployment recovery request v1\nControl: ("+SHA+r")\nHead: ("+SHA+r")\nReview: ("+NUM+r")\nOrdinary: ("+NUM+r")\nSecurity: ("+NUM+r")\nSigned-proof: ("+NUM+r")\nRelease-validation: ("+NUM+r")\nPR-Ordinary: ("+NUM+r")\nPR-Security: ("+NUM+r")\nPR-Signed-proof: ("+NUM+r")\nPR-Release-validation: ("+NUM+r")\nTag: v0\.1\.1\nSource: "+P["source"]+r"\nTag-object: "+P["tag_object"]+r"\nPublication-run: 53227803096\nPublication-request: 8295465583\nFailed-deployment: 9015524792\nPages-artifact: 18436497790\nSigned-artifact: 18435589435\nAdmission-artifact: 18435743887"
    match=re.fullmatch(pattern,c["body"]);need(match,"wrong recovery grammar")
    values=match.groups();need(values[0]==sha,"control moved")
    pr=get("/pulls/25");review=get("/pulls/25/reviews/"+values[2])
    evidence={"source":sha,"head":values[1],"review":int(values[2]),"pr":25,"tag":"v0.1.1","requested_at":c["created_at"]}
    for key,value in zip((*WORKFLOWS,*PR_WORKFLOWS),values[3:]): evidence[key]=int(value)
    runs={k:get(f"/actions/runs/{evidence[k]}") for k in (*WORKFLOWS,*PR_WORKFLOWS)}
    tree=lambda x:get("/git/commits/"+x)["tree"]["sha"]
    source(evidence,sha,pr,review,"identical",runs,"0.1.1",tree(values[1]),tree(sha))
    need([p["sha"] for p in get("/git/commits/"+sha)["parents"]]==[P["previous_control"],values[1]],"wrong recovery parent")
    for key,head in (("validation",sha),("pr_validation",values[1])):
        jobs=get(f"/actions/runs/{evidence[key]}/jobs?per_page=100")
        need(jobs["total_count"]<=100,"unbounded validation job inventory")
        for name in ("validate-source","verify-deployment-recovery"):
            need(len([j for j in jobs["jobs"] if j["name"]==name and j["head_sha"]==head and j["run_id"]==evidence[key] and j["run_attempt"]==1 and j["status"]=="completed" and j["conclusion"]=="success"])==1,"actual validation job missing")
    current=get(f"/actions/runs/{run_id}")
    title=f"PDesktop test deployment recovery {ident}"
    need(current["display_title"]==title and current["head_sha"]==sha and current["run_attempt"]==1 and current["event"]=="issue_comment" and current["actor"]["id"]==5260595 and current["path"]==".github/workflows/test-store-recovery.yml" and current["head_branch"]=="main" and current["repository"]["id"]==1520474093 and current["head_repository"]["id"]==1520474093 and current["status"]=="in_progress" and time(c["created_at"])<=time(current["created_at"]),"wrong recovery run")
    seen=False
    for page in range(1,11):
        history=get(f"/actions/workflows/test-store-recovery.yml/runs?event=issue_comment&per_page=100&page={page}")
        need(history["total_count"]<=1000,"unbounded recovery history")
        for r in history["workflow_runs"]:
            if r["id"]==run_id: seen=True
            elif r["display_title"]==title: raise Denied("duplicate recovery request")
            elif r["status"]=="completed" and r["conclusion"] in ("success","failure"):
                # Only a request with an actual executed recovery admission is terminal.
                jobs=get(f"/actions/runs/{r['id']}/jobs?per_page=100")
                need(not any(j["name"]=="verify" and j["conclusion"]!="skipped" for j in jobs["jobs"]),"previous recovery attempt requires assessment")
        if len(history["workflow_runs"])<100: break
    need(seen,"missing current recovery run")
    return sha
def main():
    mode=os.environ.get("RECOVERY_MODE")
    if mode=="verify" or mode=="revalidate": control_request()
    elif mode=="ci":
        head=os.environ["GITHUB_SHA"]
        if os.environ.get("GITHUB_EVENT_NAME")=="push":
            pr=get("/pulls/25")
            if pr.get("merge_commit_sha")!=head:
                print("Recovery readiness not applicable to unrelated main")
                return
        else:
            e=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
            need(e["pull_request"]["number"]==25 and e["pull_request"]["user"]["id"]==5260595 and e["pull_request"]["head"]["repo"]["id"]==1520474093,"wrong recovery CI context")
    else: raise Denied("invalid recovery mode")
    admitted=prior_state()
    if mode=="revalidate":
        a=get("/actions/artifacts/"+os.environ["CURRENT_ARTIFACT_ID"])
        need(a["name"]=="github-pages" and a["workflow_run"]["id"]==int(os.environ["GITHUB_RUN_ID"]) and a["digest"]=="sha256:"+os.environ["CURRENT_ARTIFACT_DIGEST"] and not a["expired"],"current Pages artifact differs")
        inventory_response=get(f"/actions/runs/{os.environ['GITHUB_RUN_ID']}/artifacts?per_page=100")
        need(inventory_response["total_count"]<=100 and len([x for x in inventory_response["artifacts"] if x["name"]=="github-pages"])==1,"ambiguous current Pages artifact")
        with tempfile.TemporaryDirectory() as tmp:
            tar=download(a["id"],Path(tmp),"artifact.tar",{"sha256":os.environ["CURRENT_ARTIFACT_DIGEST"]})
            need(digest(tar)==os.environ["CURRENT_TAR_DIGEST"],"current Pages inner TAR differs")
        print("Current Pages artifact ID/ZIP/inner TAR revalidated:",a["id"],a["digest"],os.environ["CURRENT_TAR_DIGEST"])
        return
    with tempfile.TemporaryDirectory() as tmp:
        result=verify_artifacts(Path(tmp),admitted)
        if mode=="verify":
            shutil.copyfile(Path(tmp)/"validated.tar",Path(os.environ["RUNNER_TEMP"])/"artifact.tar")
            with open(os.environ["GITHUB_OUTPUT"],"a") as out:
                for k,v in zip(("tar_digest","receipt_digest","signature_digest"),result): print(f"{k}={v}",file=out)
    print("Exact accepted recovery artifact validation passed.")
if __name__=="__main__":
    try: main()
    except Exception as exc: raise SystemExit("Recovery refused: "+(str(exc) if isinstance(exc,Denied) else type(exc).__name__))
