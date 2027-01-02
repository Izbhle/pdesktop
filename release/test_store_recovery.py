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
    need(P["enabled"] is True and P["control_pr"]==26 and P["control_issue_id"]==7446041891,"wrong recovery control")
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
    expected_deployments={P["failed_deployment"]:P["source"],P["second_deployment"]:P["prior_recovery_control"]}
    need(len(deployments)==2 and {d["id"]:d["sha"] for d in deployments}==expected_deployments and all(d["ref"]=="main" and d["environment"]=="github-pages" for d in deployments),"unexpected Pages deployment")
    statuses=get(f"/deployments/{P['failed_deployment']}/statuses?per_page=100")
    need(len(statuses)==2 and [(s["id"],s["state"]) for s in statuses]==[(P["failed_status"],"failure"),(P["progress_status"],"in_progress")],"unexpected deployment status")
    second=get(f"/deployments/{P['second_deployment']}/statuses?per_page=100")
    need([[x["id"],x["state"]] for x in second]==P["second_statuses"],"unexpected second deployment status")
    need(get("/releases?per_page=1")==[],"unexpected GitHub release")
    for path in ("","index.html","pdesktop-test.flatpakrepo","pdesktop-test.flatpakref","pdesktop-test-public.asc","repo/summary","repo/summary.idx","release-receipt.json","release-receipt.json.sig"):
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
    # Exact earlier one-shot operation was completed, with only Pages deployment
    # failed; preserve immutable application and both control revisions.
    older=get("/pulls/25")
    need(older["merged"] is True and older["merge_commit_sha"]==P["prior_recovery_control"] and older["head"]["sha"]==P["prior_recovery_head"] and actor(T,older["user"]) and older["base"]["repo"]["id"]==1520474093 and older["head"]["repo"]["id"]==1520474093,"earlier recovery control differs")
    commit=get("/git/commits/"+P["prior_recovery_control"])
    need([x["sha"] for x in commit["parents"]]==[P["previous_control"],P["prior_recovery_head"]] and commit["tree"]["sha"]==get("/git/commits/"+P["prior_recovery_head"])["tree"]["sha"],"earlier recovery lineage differs")
    review=get(f"/pulls/25/reviews/{P['prior_recovery_review']}")
    need(review["commit_id"]==P["prior_recovery_head"] and review["body"]=="PDesktop independent verdict: APPROVE\nHead: "+P["prior_recovery_head"] and actor(T,review["user"]) and review["state"] in ("COMMENTED","APPROVED"),"earlier recovery review differs")
    old_parent=get("/issues/25")
    old_request=get(f"/issues/comments/{P['prior_recovery_request']}")
    need(old_parent["id"]==P["prior_recovery_issue"] and old_parent["number"]==25 and actor(T,old_parent["user"]) and old_parent["pull_request"]["merged_at"] and old_request["issue_url"]==API+"/issues/25" and old_request["id"]==P["prior_recovery_request"] and actor(T,old_request["user"]) and old_request["author_association"]=="OWNER" and old_request["created_at"]==old_request["updated_at"],"earlier recovery canonical request differs")
    need(old_request["body"]=="PDesktop test deployment recovery request v1\nControl: f943ff259bb77807a198e8d04358a30b4199f9b7\nHead: 9dd17df32943e17effcf78fbf8fca85947b938b0\nReview: 6587728211\nOrdinary: 53240328737\nSecurity: 53240328712\nSigned-proof: 53240328674\nRelease-validation: 53240328652\nPR-Ordinary: 53239724897\nPR-Security: 53239724922\nPR-Signed-proof: 53239724968\nPR-Release-validation: 53239724906\nTag: v0.1.1\nSource: 43ad6489f9dea1af8dcd4235114b0223cde2dfc4\nTag-object: e960c479c9ec7f96fb1c1c695015622aabfe18e9\nPublication-run: 53227803096\nPublication-request: 8295465583\nFailed-deployment: 9015524792\nPages-artifact: 18436497790\nSigned-artifact: 18435589435\nAdmission-artifact: 18435743887","earlier recovery exact payload differs")
    old_run=get(f"/actions/runs/{P['prior_recovery_run']}")
    need(old_run["head_sha"]==P["prior_recovery_control"] and old_run["run_attempt"]==1 and old_run["status"]=="completed" and old_run["conclusion"]=="failure" and old_run["event"]=="issue_comment" and old_run["path"]==".github/workflows/test-store-recovery.yml" and old_run["display_title"]==f"PDesktop test deployment recovery {P['prior_recovery_request']}" and old_run["actor"]["id"]==5260595 and old_run["repository"]["id"]==1520474093 and old_run["head_repository"]["id"]==1520474093,"earlier recovery run differs")
    earlier_jobs=get(f"/actions/runs/{P['prior_recovery_run']}/jobs?per_page=100")
    expected_earlier={"verify":(164986856489,"success"),"revalidate":(164987036208,"success"),"deploy":(164987124944,"failure"),"live":(164987197556,"skipped")}
    need(earlier_jobs["total_count"]==4 and len(earlier_jobs["jobs"])==4 and {x["name"] for x in earlier_jobs["jobs"]}==set(expected_earlier),"earlier recovery job inventory differs")
    for x in earlier_jobs["jobs"]:
        need((x["id"],x["conclusion"])==expected_earlier[x["name"]] and x["head_sha"]==P["prior_recovery_control"] and x["run_id"]==P["prior_recovery_run"] and x["run_attempt"]==1 and x["status"]=="completed","earlier recovery stage differs")
    old_pin=P["prior_recovery_artifact"]
    a=get("/actions/artifacts/"+str(old_pin["id"]))
    need(a["name"]=="github-pages" and a["workflow_run"]["id"]==P["prior_recovery_run"] and a["workflow_run"]["head_sha"]==P["prior_recovery_control"] and a["digest"]=="sha256:"+old_pin["sha256"] and a["expires_at"]==old_pin["expires"] and a["size_in_bytes"]==old_pin["size"] and not a["expired"],"earlier recovery artifact differs")
    print("Exact previous control failure and prior one-shot deployment failure lineage preserved.")
    print("Exact prior accepted run, two exact failed environment deployments, three original unexpired artifacts and prior recovery artifact and nine HTTPS404 verified.")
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
    earlier=root/"earlier";earlier.mkdir()
    prior=P["prior_recovery_artifact"]
    earlier_tar=download(prior["id"],earlier,"artifact.tar",prior)
    need(digest(earlier_tar)==prior["tar"] and unpack_pages(earlier_tar,earlier/"tree")==listing,"earlier exact recovery tar differs")
    wrapper=Path("release/first-store-index.html")
    need(digest(wrapper)==P["index_sha256"] and wrapper.stat().st_size==P["index_size"] and "index.html" not in listing,"entry wrapper pin differs")
    shutil.copyfile(wrapper,site/"index.html")
    expected={**listing,"index.html":{"size":P["index_size"],"sha256":P["index_sha256"]}}
    need(inventory(site)==expected,"entry wrapper changed signed tree")
    print("Verified original signed site, earlier transport, and separately pinned entry wrapper; original Pages omission:",sorted(missing))
    return expected,digest(site/"release-receipt.json"),digest(site/"release-receipt.json.sig")

def control_request():
    need(os.environ.get("GITHUB_EVENT_NAME")=="issue_comment" and os.environ.get("GITHUB_REF")=="refs/heads/main" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1" and os.environ.get("GITHUB_ACTOR_ID")=="5260595","wrong recovery event")
    sha=get("/branches/main")["commit"]["sha"]
    need(sha==os.environ.get("GITHUB_SHA")==os.environ.get("GITHUB_WORKFLOW_SHA") and os.environ.get("GITHUB_WORKFLOW_REF")=="Izbhle/pdesktop/.github/workflows/test-store-recovery.yml@refs/heads/main","wrong current control")
    ident=int(os.environ["REQUEST_COMMENT_ID"]); run_id=int(os.environ["GITHUB_RUN_ID"])
    need(positive(ident) and positive(run_id),"invalid recovery request/run ID")
    c=get(f"/issues/comments/{ident}"); issue=get("/issues/26")
    need(issue["id"]==P["control_issue_id"] and issue["number"]==26 and issue["state"]=="closed" and actor(T,issue["user"]) and issue["pull_request"]["merged_at"] and c["id"]==ident and c["issue_url"]==issue["url"] and actor(T,c["user"]) and c["author_association"]=="OWNER" and c["created_at"]==c["updated_at"] and issue["url"]==API+"/issues/26" and issue["pull_request"]["url"]==API+"/pulls/26" and time(issue["pull_request"]["merged_at"])<=time(c["created_at"]),"wrong recovery comment")
    event=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    need(event["action"]=="created" and actor(T,event["sender"]) and event["issue"]["id"]==P["control_issue_id"] and event["repository"]["id"]==1520474093 and all(event["comment"][k]==c[k] for k in ("id","body","issue_url","created_at","updated_at")),"event/server mismatch")
    pattern=r"PDesktop final hosting recovery request v1\nControl: ("+SHA+r")\nHead: ("+SHA+r")\nReview: ("+NUM+r")\nOrdinary: ("+NUM+r")\nSecurity: ("+NUM+r")\nSigned-proof: ("+NUM+r")\nRelease-validation: ("+NUM+r")\nPR-Ordinary: ("+NUM+r")\nPR-Security: ("+NUM+r")\nPR-Signed-proof: ("+NUM+r")\nPR-Release-validation: ("+NUM+r")\nTag: v0\.1\.1\nSource: "+P["source"]+r"\nTag-object: "+P["tag_object"]+r"\nPublication-run: 53227803096\nPublication-request: 8295465583\nFailed-deployment: 9015524792\nPages-artifact: 18436497790\nSigned-artifact: 18435589435\nAdmission-artifact: 18435743887\nPrior-recovery-run: 53275816379\nPrior-recovery-request: 8303306578\nPrior-recovery-artifact: 18456991040\nEntry-sha256: "+P["index_sha256"]
    match=re.fullmatch(pattern,c["body"]);need(match,"wrong recovery grammar")
    values=match.groups();need(values[0]==sha,"control moved")
    pr=get("/pulls/26");review=get("/pulls/26/reviews/"+values[2])
    evidence={"source":sha,"head":values[1],"review":int(values[2]),"pr":26,"tag":"v0.1.1","requested_at":c["created_at"]}
    for key,value in zip((*WORKFLOWS,*PR_WORKFLOWS),values[3:]): evidence[key]=int(value)
    runs={k:get(f"/actions/runs/{evidence[k]}") for k in (*WORKFLOWS,*PR_WORKFLOWS)}
    tree=lambda x:get("/git/commits/"+x)["tree"]["sha"]
    source(evidence,sha,pr,review,"identical",runs,"0.1.1",tree(values[1]),tree(sha))
    need([p["sha"] for p in get("/git/commits/"+sha)["parents"]]==[P["prior_recovery_control"],values[1]],"wrong recovery parent")
    for key,head in (("validation",sha),("pr_validation",values[1])):
        jobs=get(f"/actions/runs/{evidence[key]}/jobs?per_page=100")
        need(jobs["total_count"]<=100,"unbounded validation job inventory")
        for name in ("validate-source","verify-deployment-recovery"):
            need(len([j for j in jobs["jobs"] if j["name"]==name and j["head_sha"]==head and j["run_id"]==evidence[key] and j["run_attempt"]==1 and j["status"]=="completed" and j["conclusion"]=="success"])==1,"actual validation job missing")
    current=get(f"/actions/runs/{run_id}")
    title=f"PDesktop final hosting recovery {ident}"
    need(current["display_title"]==title and current["head_sha"]==sha and current["run_attempt"]==1 and current["event"]=="issue_comment" and current["actor"]["id"]==5260595 and current["path"]==".github/workflows/test-store-recovery.yml" and current["head_branch"]=="main" and current["repository"]["id"]==1520474093 and current["head_repository"]["id"]==1520474093 and current["status"]=="in_progress" and time(c["created_at"])<=time(current["created_at"]),"wrong recovery run")
    seen=False
    for page in range(1,11):
        history=get(f"/actions/workflows/test-store-recovery.yml/runs?event=issue_comment&per_page=100&page={page}")
        need(history["total_count"]<=1000,"unbounded recovery history")
        for r in history["workflow_runs"]:
            if r["id"]==run_id: seen=True
            elif r["display_title"]==title: raise Denied("duplicate recovery request")
            elif r["id"]==P["prior_recovery_run"]: continue
            elif r["status"]!="completed" and r.get("actor",{}).get("id")==5260595:
                candidate=re.fullmatch(r"PDesktop final hosting recovery ("+NUM+r")",r.get("display_title",""))
                if candidate:
                    other=get("/issues/comments/"+candidate[1])
                    if actor(T,other.get("user",{})) and other.get("issue_url")==API+"/issues/26" and isinstance(other.get("body"),str) and other["body"].startswith("PDesktop final hosting recovery request v1"):
                        raise Denied("conflicting in-flight final recovery")
            elif r["status"]=="completed" and r["conclusion"] in ("success","failure"):
                # Only a request with an actual executed recovery admission is terminal.
                jobs=get(f"/actions/runs/{r['id']}/jobs?per_page=100")
                need(not any(j["name"]=="verify" and j["conclusion"]!="skipped" for j in jobs["jobs"]),"previous recovery attempt requires assessment")
        if len(history["workflow_runs"])<100: break
    need(seen,"missing current recovery run")
    return sha
def ci_context():
    if os.environ.get("GITHUB_EVENT_NAME")=="push":
        pr=get("/pulls/26")
        if pr.get("merge_commit_sha")!=os.environ["GITHUB_SHA"]:
            print("Recovery readiness not applicable to unrelated main")
            return False
    else:
        e=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        pr=e["pull_request"]
        need(os.environ.get("GITHUB_EVENT_NAME")=="pull_request" and pr["number"]==26 and actor(T,pr["user"]) and pr["head"]["repo"]["id"]==1520474093 and pr["base"]["repo"]["id"]==1520474093 and pr["base"]["ref"]=="main","wrong recovery CI context")
    return True
def emit(values):
    with open(os.environ["GITHUB_OUTPUT"],"a") as out:
        for key,value in values.items(): print(f"{key}={value}",file=out)
def current_artifact():
    ident=os.environ["CURRENT_ARTIFACT_ID"]
    need(re.fullmatch(NUM,ident),"invalid current artifact ID")
    a=get("/actions/artifacts/"+ident)
    current=get("/actions/runs/"+os.environ["GITHUB_RUN_ID"])
    need(current["repository"]["id"]==1520474093 and current["head_repository"]["id"]==1520474093 and a["workflow_run"]["head_sha"]==current["head_sha"],"current Pages artifact head differs")
    need(str(a["id"])==ident and a["name"]=="github-pages" and a["workflow_run"]["id"]==int(os.environ["GITHUB_RUN_ID"]) and not a["expired"] and re.fullmatch("sha256:"+DIGEST,a["digest"]),"current Pages artifact differs")
    inventory_response=get(f"/actions/runs/{os.environ['GITHUB_RUN_ID']}/artifacts?per_page=100")
    need(inventory_response["total_count"]<=100 and [x["id"] for x in inventory_response["artifacts"] if x["name"]=="github-pages"]==[a["id"]],"ambiguous current Pages artifact")
    return a
def verify_official_tar(tar,root,expected):
    # The official GNU tar action archives "." with explicit directories.
    with tarfile.open(tar,"r:*") as t:
        members=t.getmembers()
        need(members and members[0].name=="." and members[0].isdir(),"official Pages root directory missing")
        expected_dirs={p.as_posix() for name in expected for p in PurePosixPath(name).parents}
        dirs=[PurePosixPath(m.name).as_posix() for m in members if m.isdir()]
        need(len(dirs)==len(set(dirs)) and set(dirs)==expected_dirs,"unexpected official Pages directory inventory")
    need(unpack_pages(tar,root)==expected,"official Pages signed tree or wrapper differs")
def main():
    mode=os.environ.get("RECOVERY_MODE")
    if mode in ("verify","revalidate") or mode=="post-upload" and os.environ.get("GITHUB_EVENT_NAME")=="issue_comment": control_request()
    elif mode in ("ci","post-upload"):
        if not ci_context(): return
    else: raise Denied("invalid recovery mode")
    admitted=prior_state()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        expected,receipt_digest,signature_digest=verify_artifacts(root,admitted)
        if mode in ("verify","ci"):
            dest=Path(os.environ["RUNNER_TEMP"])/"accepted-site"
            shutil.copytree(root/"site",dest)
            need(inventory(dest)==expected,"accepted staging differs")
            emit({"prepared":"true","receipt_digest":receipt_digest,"signature_digest":signature_digest})
        else:
            a=current_artifact()
            tarroot=root/"current";tarroot.mkdir()
            tar=download(a["id"],tarroot,"artifact.tar",{"sha256":a["digest"].removeprefix("sha256:")})
            verify_official_tar(tar,tarroot/"tree",expected)
            if mode=="post-upload":
                local=Path(os.environ["RUNNER_TEMP"])/"artifact.tar"
                need(digest(local)==digest(tar),"official local TAR and uploaded bytes differ")
                emit({"tar_digest":digest(tar),"artifact_digest":a["digest"].removeprefix("sha256:")})
            else:
                need(a["digest"]=="sha256:"+os.environ["CURRENT_ARTIFACT_DIGEST"] and digest(tar)==os.environ["CURRENT_TAR_DIGEST"],"current Pages wrapper/TAR differs")
            print("Official Pages artifact ID/ZIP/inner TAR revalidated:",a["id"],a["digest"],digest(tar))
    print("Exact accepted signed bytes and separately pinned wrapper validation passed.")
if __name__=="__main__":
    try: main()
    except Exception as exc: raise SystemExit("Recovery refused: "+(str(exc) if isinstance(exc,Denied) else type(exc).__name__))
