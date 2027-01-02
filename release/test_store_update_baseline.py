#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read only the exact independently accepted public baseline; no signing."""
import json,re,hashlib,sys,os
from pathlib import Path,PurePosixPath
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor
from test_store_admit import fetch,API
from test_store_gate import need,DIGEST,require_enabled,identity,actor
from test_store_artifact import inventory,validate_shape,REPO_PATHS,REPO_FIXED,MAX_BYTES,digest
from test_store_public import verify_signature
P=json.loads(Path("release/test-store-update-baseline.json").read_text())
T=json.loads(Path("release/test-store-trust.json").read_text())
TOP={".nojekyll","payload.json","pdesktop-test.flatpakrepo","pdesktop-test.flatpakref","pdesktop-test-public.asc"}
def validate_path(name):
    need(type(name) is str and len(name)<=512,"invalid baseline path")
    path=PurePosixPath(name)
    need(path.parts and path.as_posix()==name and not path.is_absolute() and ".." not in path.parts,"unsafe baseline path")
    need(name in TOP or name.startswith("repo/") and (name[5:] in REPO_FIXED or any(pattern.fullmatch(name[5:]) for pattern in REPO_PATHS)),"unexpected baseline path")
    return path
def snapshot(root):
    root=Path(root);root.mkdir(exist_ok=False)
    require_enabled(T)
    need(P["url"]==T["expected_test_url"] and P["app_ref"]==T["app_ref"] and P["primary_fingerprint"]==T["primary_fingerprint"] and P["signing_subkey_fingerprint"]==T["signing_subkey_fingerprint"],"baseline trust differs")
    base=P["url"]
    raw=fetch(base+"release-receipt.json")
    signature=fetch(base+"release-receipt.json.sig")
    need(hashlib.sha256(raw).hexdigest()==P["receipt_sha256"] and hashlib.sha256(signature).hexdigest()==P["signature_sha256"],"live baseline receipt or signature differs")
    (root/"release-receipt.json").write_bytes(raw)
    (root/"release-receipt.json.sig").write_bytes(signature)
    verify_signature(T,Path(T["public_certificate"]),root/"release-receipt.json.sig",root/"release-receipt.json")
    receipt=json.loads(raw)
    for k in ("tag","source","tag_object","commit","app_ref","primary_fingerprint","signing_subkey_fingerprint"):
        need(receipt.get(k)==P[k],"baseline receipt field differs: "+k)
    need(receipt.get("environment")=="test" and receipt.get("repository_id")==1520474093 and receipt.get("workflow_run_id")==P["original_publication_run"],"baseline provenance differs")
    files=receipt.get("files")
    need(type(files) is dict and len(files)==P["inventory_count"]<=1000,"baseline inventory bound")
    total=0
    for name,value in files.items():
        validate_path(name)
        need(type(value) is dict and set(value)=={"size","sha256"} and type(value["size"]) is int and value["size"]>=0 and re.fullmatch(DIGEST,value["sha256"]),"invalid baseline file evidence")
        total+=value["size"]
        need(total<=MAX_BYTES,"baseline size bound")
    def fetch_file(item):
        name,value=item
        path=validate_path(name)
        data=fetch(base+"/".join(quote(part,safe="") for part in path.parts),limit=value["size"])
        need(len(data)==value["size"] and hashlib.sha256(data).hexdigest()==value["sha256"],"baseline signed file differs: "+name)
        target=root/path;target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as out: out.write(data)
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(fetch_file,files.items()))
    need((root/"pdesktop-test-public.asc").read_bytes()==Path(T["public_certificate"]).read_bytes(),"served certificate differs")
    need(receipt["files"]==inventory(root,("release-receipt.json","release-receipt.json.sig")) and validate_shape(root,"site")==P["commit"] and receipt["payload_digest"]==digest(root/"payload.json"),"baseline full signed shape differs")
    wrapper=fetch(base+"index.html",limit=P["wrapper_size"])
    need(len(wrapper)==P["wrapper_size"] and hashlib.sha256(wrapper).hexdigest()==P["wrapper_sha256"] and fetch(base,limit=P["wrapper_size"])==wrapper,"live prior wrapper differs")
    print("Exact live v0.1.1 receipt, signature, separately confirmed certificate, ref, signed inventory and hosting wrapper verified:",len(files),"files",total,"bytes")
    return receipt
def history():
    token=os.environ["GH_TOKEN"]
    get=lambda path:json.loads(fetch(API+path,token))
    identity(T,get(""))
    ref=get("/git/ref/tags/"+P["tag"])
    need(ref["object"]["type"]=="tag" and ref["object"]["sha"]==P["tag_object"],"baseline immutable tag differs")
    obj=get("/git/tags/"+P["tag_object"])
    need(obj["object"]["type"]=="commit" and obj["object"]["sha"]==P["source"],"baseline immutable source differs")
    run=get(f"/actions/runs/{P['live_deployment_run']}")
    need(run["head_sha"]==P["hosting_control"] and run["event"]=="issue_comment" and run["run_attempt"]==1 and run["status"]=="completed" and run["conclusion"]=="success" and run["actor"]["id"]==5260595 and run["repository"]["id"]==1520474093 and run["display_title"]==f"PDesktop final hosting recovery {P['live_deployment_request']}","live publication run differs")
    jobs=get(f"/actions/runs/{P['live_deployment_run']}/jobs?per_page=100")
    need(jobs["total_count"]==4 and all(j["conclusion"]=="success" and j["run_attempt"]==1 and j["head_sha"]==P["hosting_control"] and j["run_id"]==P["live_deployment_run"] for j in jobs["jobs"]),"live publication jobs differ")
    need(any(j["name"]=="deploy" and j["id"]==P["live_deploy_job"] for j in jobs["jobs"]) and any(j["name"]=="live" and j["id"]==P["live_verify_job"] for j in jobs["jobs"]),"actual live job differs")
    records=get("/deployments?environment=github-pages&per_page=100")
    need(len(records)==3 and {d["id"] for d in records if d["id"] in (9015524792,9021151338)}=={9015524792,9021151338},"unexpected deployment inventory")
    for d in records:
        need(d["environment"]=="github-pages" and d["ref"]=="main","unexpected deployment context")
        statuses=get(f"/deployments/{d['id']}/statuses?per_page=100")
        need(statuses,"missing deployment statuses")
        if d["id"]==9015524792:
            need(d["sha"]==P["source"] and [(x["id"],x["state"]) for x in statuses]==[(26392233557,"failure"),(26392231149,"in_progress")],"first failed deployment differs")
        elif d["id"]==9021151338:
            need(d["sha"]=="f943ff259bb77807a198e8d04358a30b4199f9b7" and [(x["id"],x["state"]) for x in statuses]==[(26411841618,"failure"),(26411834966,"in_progress"),(26411833597,"queued"),(26411833049,"waiting")],"second failed deployment differs")
        else:
            need(d["id"]==P["live_deployment_id"] and d["sha"]==P["hosting_control"] and [[x["id"],x["state"]] for x in statuses]==P["live_deployment_statuses"] and statuses[0]["state"]=="success" and statuses[0].get("environment_url")==P["url"] and statuses[0]["log_url"]==f"https://github.com/Izbhle/pdesktop/actions/runs/{P['live_deployment_run']}/job/{P['live_deploy_job']}","successful baseline deployment differs")
            print("Actual latest live deployment ID/status inventory:",d["id"],[(x["id"],x["state"]) for x in statuses])
    print("Exact three prior deployment histories and latest successful baseline run verified.")
if __name__=="__main__":
    try:
        if sys.argv[1]=="--history": history();snapshot(sys.argv[2])
        else: snapshot(sys.argv[1])
    except Exception as exc:
        from test_store_gate import Denied
        raise SystemExit("Baseline refused: "+(str(exc) if isinstance(exc,Denied) else type(exc).__name__))
