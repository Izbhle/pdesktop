#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Future narrowly scoped annotated-tag mutation only; never publish."""
import datetime as dt
import json
import os
from pathlib import Path
import urllib.error
import urllib.request
from test_store_admit import API,fetch,opener
from test_store_gate import *

def post(path, value):
    req=urllib.request.Request(API+path,method="POST",
        headers={"Authorization":"Bearer "+os.environ["GH_TOKEN"],"Accept":"application/vnd.github+json","Content-Type":"application/json","User-Agent":"PDesktop-tag-only"},
        data=json.dumps(value).encode())
    with opener.open(req,timeout=15) as result:
        need(result.status==201,"tag API did not create object/ref")
        data=result.read(1000001);need(len(data)<=1000000,"tag response exceeds bound")
        return json.loads(data)

def create_immutable_tag(get, post, absent_ref, sha, tag, message, date):
    need(get("/branches/main")["commit"]["sha"]==sha,"main moved before tag")
    need(absent_ref(),"tag already exists")
    refpath="/git/ref/tags/"+tag
    # Separate immutable annotated object and ref creation; no update/force route.
    created=post("/git/tags",{"tag":tag,"message":message,"object":sha,"type":"commit","tagger":{"name":"PDesktop test-store release","email":"5260595+Izbhle@users.noreply.github.com","date":date}})
    annotation=created.get("sha")
    need(type(annotation) is str and re.fullmatch(SHA,annotation),"tag object receipt missing")
    need(get("/branches/main")["commit"]["sha"]==sha,"main moved before ref creation")
    need(absent_ref(),"tag ref appeared; stop without overwrite")
    result=post("/git/refs",{"ref":"refs/tags/"+tag,"sha":annotation})
    need(result.get("ref")=="refs/tags/"+tag and result.get("object",{}).get("sha")==annotation,"tag ref receipt mismatch")
    live=get(refpath); obj=get("/git/tags/"+annotation)
    need(live.get("ref")=="refs/tags/"+tag and live.get("object",{}).get("type")=="tag" and live["object"].get("sha")==annotation,"tag ref readback mismatch")
    need(get("/branches/main")["commit"]["sha"]==sha,"main moved after tag creation; reconcile immutable tag")
    need(obj.get("tag")==tag and obj.get("message")==message and obj.get("object",{}).get("sha")==sha and obj["object"].get("type")=="commit","tag annotation readback mismatch")
    return annotation

def main():
    trust=json.loads(Path("release/test-store-trust.json").read_text())
    require_enabled(trust)
    need(os.environ.get("GITHUB_EVENT_NAME")=="issue_comment" and os.environ.get("GITHUB_REF")=="refs/heads/main" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1" and os.environ.get("GITHUB_ACTOR_ID")=="5260595","tag-only trusted first attempt required")
    need(os.environ.get("GITHUB_WORKFLOW_REF")=="Izbhle/pdesktop/.github/workflows/test-store-tag.yml@refs/heads/main","tag-only workflow identity mismatch")
    run_id=int(os.environ["GITHUB_RUN_ID"])
    sha=os.environ["ADMITTED_SOURCE"]
    comment_id=int(os.environ["ADMITTED_REQUEST_ID"])
    tag=os.environ["ADMITTED_TAG"]
    need(re.fullmatch(SHA,sha) and sha==os.environ.get("GITHUB_SHA") and sha==os.environ.get("GITHUB_WORKFLOW_SHA") and positive(comment_id) and positive(run_id) and tag==FIRST_TAG,"tag-only admitted values invalid")
    body=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    parsed=parse(body.get("comment",{}).get("body"))
    need(parsed["kind"]=="tag" and parsed["source"]==sha and parsed["tag"]==tag and parsed["pr"]==trust["release_issue_number"],"event tag-only admission mismatch")
    # Public canonical readback immediately before the write job; the
    # tag job does not need (or receive) issues:read or other write grants.
    repo_public=json.loads(fetch(API))
    issue_public=json.loads(fetch(API+f"/issues/{trust['release_issue_number']}"))
    comment_public=json.loads(fetch(API+f"/issues/comments/{comment_id}"))
    fresh=request(trust,repo_public,issue_public,comment_public,comment_id)
    need(fresh["source"]==sha and fresh["tag"]==tag,"tag request changed after admission")
    event(trust,body,"tag",comment_id,comment_public)
    token=os.environ["GH_TOKEN"]
    get=lambda path:json.loads(fetch(API+path,token))
    identity(trust,get(""))
    need(get("/branches/main")["commit"]["sha"]==sha,"main moved before tag")
    failed_ref=get("/git/ref/tags/"+FAILED_FIRST["tag"])
    need(failed_ref.get("object",{}).get("type")=="tag" and failed_ref["object"].get("sha")==FAILED_FIRST["tag_object"],"failed immutable tag changed before recovery tag")
    refpath="/git/ref/tags/"+tag
    need(fetch(API+refpath,token,allow_absent=True) is None,"tag already exists")
    message=tag_annotation({**parsed,"request_id":comment_id},run_id)
    date=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    annotation=create_immutable_tag(get,post,lambda:fetch(API+refpath,token,allow_absent=True) is None,sha,tag,message,date)
    print("Verified immutable annotated tag-only receipt:",tag,sha,annotation,"request",comment_id,"run",run_id)
if __name__=="__main__":
    try: main()
    except Exception as exc:
        # Never retry uncertain mutation; reconcile exact ref from externally
        # verified state before any new action. No publication from this path.
        raise SystemExit("Tag-only refused or unconfirmed: "+(str(exc) if isinstance(exc,Denied) else type(exc).__name__))
