#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded nonsecret readiness probe. No signing, tag, or deployment."""
import json
import os
from pathlib import Path
import subprocess
from test_store_admit import API, fetch
from test_store_gate import identity,need,recovery_history,no_conflicting_publication

def main():
    trust=json.loads(Path("release/test-store-trust.json").read_text())
    need(trust.get("activation_route")=="pr-conversation" and trust.get("release_issue_number")==23 and trust.get("release_issue_id")==7439711408,"wrong activation anchor")
    need(trust.get("expected_test_url")=="https://izbhle.github.io/pdesktop/","wrong intended test endpoint")
    need(os.environ.get("GITHUB_REPOSITORY_ID")=="1520474093" and os.environ.get("GITHUB_REPOSITORY_OWNER_ID")=="5260595","wrong repository context")
    event=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    if os.environ.get("GITHUB_EVENT_NAME")=="pull_request":
        pr=event["pull_request"]
        need(pr["number"]==23 and pr["user"]["id"]==5260595 and pr["user"]["type"]=="User" and pr["head"]["repo"]["id"]==1520474093 and pr["base"]["repo"]["id"]==1520474093 and pr["base"]["ref"]=="main","wrong readiness PR")
        sha=pr["head"]["sha"]
    else:
        need(os.environ.get("GITHUB_EVENT_NAME")=="push" and os.environ.get("GITHUB_REF")=="refs/heads/main","wrong readiness event")
        sha=os.environ["GITHUB_SHA"]
        # This first-store readiness is required on the exact activation merge,
        # not unrelated future main revisions after publication.
        try:
            pr=json.loads(fetch(API+"/pulls/23",os.environ["GH_TOKEN"]))
        except Exception as exc:
            from test_store_gate import Denied
            raise Denied("historical activation PR identity lookup failed: "+(str(exc) if isinstance(exc,Denied) else type(exc).__name__)) from None
        need(pr.get("number")==23 and pr.get("user",{}).get("id")==5260595 and pr.get("base",{}).get("ref")=="main" and pr.get("base",{}).get("repo",{}).get("id")==1520474093 and pr.get("head",{}).get("repo",{}).get("id")==1520474093 and pr.get("merged") is True,"activation PR identity unavailable")
        if pr.get("merge_commit_sha")!=sha:
            print("Initial-store readiness not applicable to unrelated main revision:",sha)
            return
    need(subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==sha,"readiness source mismatch")
    token=os.environ["GH_TOKEN"]
    repo=json.loads(fetch(API,token))
    identity(trust,repo)
    get=lambda path:json.loads(fetch(API+path,token))
    recovery_history(trust,repo,get)
    no_conflicting_publication(trust,get)
    need(fetch(API+"/git/ref/tags/v0.1.1",token,allow_absent=True) is None,"recovery tag already exists")
    print("Exact historical v0.1.0 immutable tag and failed pre-signing publication verified; v0.1.1 absent.")
    print("Repository metadata identity verified; has_pages:",repo.get("has_pages"))
    deployments=json.loads(fetch(API+"/deployments?environment=github-pages&per_page=100&page=1",token))
    need(deployments==[],"prior github-pages deployment history requires assessment")
    print("Canonical github-pages deployment inventory empty.")
    for path in ("","pdesktop-test.flatpakrepo","pdesktop-test.flatpakref","pdesktop-test-public.asc","repo/summary","repo/summary.idx","release-receipt.json","release-receipt.json.sig"):
        need(fetch(trust["expected_test_url"]+path,allow_absent=True) is None,"existing test store path requires assessment: "+path)
        print("Verified HTTPS 404:",trust["expected_test_url"]+path)
    print("Exact read-only initial absence verified on source:",sha)
if __name__=="__main__":
    try: main()
    except Exception as exc:
        from test_store_gate import Denied
        raise SystemExit("Readiness refused: "+(str(exc) if isinstance(exc,Denied) else type(exc).__name__))
