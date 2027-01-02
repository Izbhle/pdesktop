#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Scope update proof to exact owner PR36 and the actual merged revision."""
import json,os,subprocess,sys
sys.dont_write_bytecode=True
from pathlib import Path
from test_store_admit import API,fetch
from test_store_gate import need
def main():
    need(os.environ.get("GITHUB_REPOSITORY_ID")=="1520474093" and os.environ.get("GITHUB_REPOSITORY_OWNER_ID")=="5260595","wrong update repository")
    if os.environ.get("GITHUB_EVENT_NAME")=="pull_request":
        pr=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())["pull_request"]
        sha=pr["head"]["sha"]
        applicable=True
    else:
        need(os.environ.get("GITHUB_EVENT_NAME")=="push" and os.environ.get("GITHUB_REF")=="refs/heads/main","wrong update event")
        sha=os.environ["GITHUB_SHA"]
        pr=json.loads(fetch(API+"/pulls/36",os.environ["GH_TOKEN"]))
        need(pr.get("merged") is True,"update PR not merged")
        applicable=pr.get("merge_commit_sha")==sha
    need(pr["number"]==36 and pr["user"]["id"]==5260595 and pr["user"]["type"]=="User" and pr["head"]["repo"]["id"]==1520474093 and pr["base"]["repo"]["id"]==1520474093 and pr["base"]["ref"]=="main","wrong update PR identity")
    need(subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==sha,"wrong update checkout")
    with open(os.environ["GITHUB_OUTPUT"],"a") as out: print("applicable="+str(applicable).lower(),file=out)
    print("Forward proof applicability:",applicable,sha)
if __name__=="__main__":main()
