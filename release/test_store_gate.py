#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fail-closed request and exact reviewed-revision gate; no mutation API."""
import datetime as dt
import json
import re
from pathlib import Path

class Denied(ValueError):
    pass

def need(value, reason):
    if not value:
        raise Denied(reason)

SHA = r"[0-9a-f]{40}"
DIGEST = r"[0-9a-f]{64}"
NUM = r"[1-9][0-9]{0,15}"
TAG = r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
GRAMMAR = re.compile(
    rf"PDesktop test (?P<kind>tag|publication) request v1\nTag: (?P<tag>{TAG})\n"
    rf"Source: (?P<source>{SHA})\nPR: (?P<pr>{NUM})\n"
    rf"Review: (?P<review>{NUM})\nHead: (?P<head>{SHA})\n"
    rf"Ordinary: (?P<ordinary>{NUM})\nSecurity: (?P<security>{NUM})\n"
    rf"Signed-proof: (?P<signed>{NUM})\nRelease-validation: (?P<validation>{NUM})\n"
    rf"PR-Ordinary: (?P<pr_ordinary>{NUM})\nPR-Security: (?P<pr_security>{NUM})\n"
    rf"PR-Signed-proof: (?P<pr_signed>{NUM})\nPR-Release-validation: (?P<pr_validation>{NUM})\n"
    rf"Prior-receipt: (?P<prior>none|{DIGEST})(?:\nTag-request: (?P<tag_request>{NUM})\nTag-run: (?P<tag_run>{NUM}))?"
)
FIRST_TAG="v0.1.1"
FAILED_FIRST={
    "tag":"v0.1.0","tag_object":"4e8e91a940cbbc25587dd29b7bcffbffc56e9b3d",
    "source":"5df0834bac870ef570606a736d91e1e41d0f346d",
    "pr":22,"issue_id":7438044251,
    "tag_request":8293810384,"tag_run":53217819132,
    "publication_request":8294220300,"publication_run":53220260383,
    "build_job":164809023344,
}
WORKFLOWS = {
    "ordinary": "Verify development baseline",
    "security": "Security",
    "signed": "Signed local Flatpak proof",
    "validation": "Test-store source validation",
}
PR_WORKFLOWS={"pr_"+key:key for key in WORKFLOWS}
WORKFLOW_PATHS={"ordinary":".github/workflows/verify.yml", "security":".github/workflows/security.yml", "signed":".github/workflows/signed-local.yml", "validation":".github/workflows/test-store-validation.yml"}
def positive(value):
    return type(value) is int and 0 < value <= 9007199254740991

def parse(body, expected_tag=FIRST_TAG):
    need(type(body) is str, "request body invalid")
    match = GRAMMAR.fullmatch(body)
    need(match, "request grammar rejected")
    result = match.groupdict()
    need((result["kind"]=="publication")==bool(result["tag_request"] and result["tag_run"]), "distinct tag-only/publication grammar required")
    for key in ("pr", "review", *WORKFLOWS, *PR_WORKFLOWS, *(("tag_request","tag_run") if result["kind"]=="publication" else ())):
        result[key] = int(result[key])
        need(positive(result[key]), "request ID invalid")
    if result["kind"]=="tag":
        del result["tag_request"],result["tag_run"]
    need(expected_tag in (FIRST_TAG,FAILED_FIRST["tag"]) and result["tag"]==expected_tag and result["prior"]=="none","only assessed first-store version")
    return result

def version(tag):
    need(type(tag) is str and re.fullmatch(TAG, tag), "regular tag required")
    return tuple(map(int, tag[1:].split(".")))

def time(value):
    need(type(value) is str and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value), "timestamp invalid")
    try:
        return dt.datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError as exc:
        raise Denied("timestamp invalid") from exc

def identity(trust, repo):
    need(repo.get("id") == trust["repository_id"] == 1520474093, "repository ID mismatch")
    need(repo.get("owner",{}).get("id") == trust["owner_id"] == 5260595, "owner ID mismatch")
    need(repo.get("full_name") == trust["repository"] == "Izbhle/pdesktop", "repository mismatch")
    need(repo.get("default_branch") == trust["branch"] == "main", "default branch mismatch")

def actor(trust, value):
    return value.get("type") == "User" and value.get("id") == trust["owner_id"]

def require_enabled(trust):
    need(trust.get("schema") == 1 and trust.get("enabled") is True, "test distribution disabled")
    need(trust.get("initial_pages_absence_verified") is True,"initial Pages absence not assessed")
    need(trust.get("activation_route")=="pr-conversation","wrong activation route")
    need(positive(trust.get("release_issue_number")) and positive(trust.get("release_issue_id")), "release issue not activated")
    need(trust.get("first_store_version")==FIRST_TAG and trust.get("failed_first_store")==FAILED_FIRST,"unassessed first-store recovery pins")
    for key in ("primary_fingerprint","signing_subkey_fingerprint"):
        need(type(trust.get(key)) is str and re.fullmatch(r"[A-F0-9]{40}", trust[key]), "untrusted certificate pin")
    need(trust["primary_fingerprint"] != trust["signing_subkey_fingerprint"], "separate signing subkey required")
    need(trust.get("public_certificate") == "release/pdesktop-test-public.asc", "certificate not pinned")
    need(type(trust.get("public_certificate_sha256")) is str and re.fullmatch(DIGEST,trust["public_certificate_sha256"]),"certificate digest not pinned")
    need(trust.get("expected_test_url") == "https://izbhle.github.io/pdesktop/", "unexpected test host")
    need(trust.get("app_ref") == "app/io.github.izbhle.pdesktop.Dev/x86_64/test", "unexpected app ref")

def request(trust, repo, issue, comment, requested_id, expected_tag=FIRST_TAG):
    identity(trust, repo)
    need(positive(requested_id) and comment.get("id") == requested_id, "comment ID mismatch")
    need(issue.get("id") == trust["release_issue_id"] and issue.get("number") == trust["release_issue_number"], "release issue mismatch")
    need(isinstance(issue.get("pull_request"),dict) and issue.get("state") == "closed" and actor(trust,issue.get("user",{})), "merged owner PR Conversation required")
    need(issue["pull_request"].get("url")==f"https://api.github.com/repos/{trust['repository']}/pulls/{issue['number']}" and issue["pull_request"].get("merged_at"),"PR Conversation not merged")
    expected = f"https://api.github.com/repos/{trust['repository']}/issues/{issue['number']}"
    need(issue.get("url") == expected and comment.get("issue_url") == expected, "comment parent mismatch")
    need(actor(trust,comment.get("user",{})) and comment.get("author_association") == "OWNER", "not canonical owner request")
    need(comment.get("created_at") == comment.get("updated_at"), "edited request rejected")
    result = parse(comment.get("body"),expected_tag)
    need(result["pr"]==trust["release_issue_number"],"request is not pinned activation PR")
    need(time(issue["pull_request"]["merged_at"])<=time(comment["created_at"]),"request predates PR merge")
    result["request_id"] = requested_id
    result["requested_at"] = comment["created_at"]
    time(result["requested_at"])
    return result

def event(trust, payload, kind, requested_id, canonical):
    need(payload.get("action")=="created" and actor(trust,payload.get("sender",{})),"only owner created Conversation event")
    identity(trust,payload.get("repository",{}))
    issue=payload.get("issue",{})
    need(issue.get("id")==trust["release_issue_id"] and issue.get("number")==trust["release_issue_number"] and issue.get("pull_request"),"event PR Conversation mismatch")
    comment=payload.get("comment",{})
    need(comment.get("id")==requested_id and actor(trust,comment.get("user",{})),"event comment identity mismatch")
    for key in ("id","body","issue_url","created_at","updated_at"):
        need(comment.get(key)==canonical.get(key),"event/server comment mismatch")
    need(parse(canonical["body"])["kind"]==kind,"wrong request operation")

def tag_annotation(admitted, run_id):
    need(admitted["kind"]=="tag" and positive(run_id),"not tag-only request")
    return f"PDesktop test tag v1\nRequest: {admitted['request_id']}\nRun: {run_id}\nSource: {admitted['source']}"

def tag_history(publication, tag_request, run, jobs, annotation):
    need(publication["kind"]=="publication" and tag_request["kind"]=="tag","distinct operations required")
    need(publication["tag_request"]==tag_request["request_id"] and publication["tag_run"]==run.get("id"),"tag-only receipt mismatch")
    for key in ("source","tag","pr","review","head",*WORKFLOWS,*PR_WORKFLOWS,"prior"):
        need(publication[key]==tag_request[key],"tag-only evidence mismatch")
    need(publication["request_id"]>tag_request["request_id"] and time(publication["requested_at"])>time(tag_request["requested_at"]),"publication must be later distinct request")
    need(run.get("path")==".github/workflows/test-store-tag.yml" and run.get("event")=="issue_comment" and run.get("head_sha")==publication["source"] and run.get("head_branch")=="main" and run.get("run_attempt")==1 and run.get("status")=="completed" and run.get("conclusion")=="success","tag-only run not exact successful")
    need(run.get("actor",{}).get("id")==5260595 and run.get("repository",{}).get("id")==1520474093 and run.get("head_repository",{}).get("id")==1520474093 and run.get("display_title")==f"PDesktop test tag request {tag_request['request_id']}","tag-only run identity mismatch")
    need(time(run["updated_at"])<=time(publication["requested_at"]),"publication predates tag acceptance")
    need(len([j for j in jobs if j.get("name")=="create-tag" and j.get("conclusion")=="success" and j.get("status")=="completed" and j.get("run_id")==run["id"] and j.get("head_sha")==publication["source"] and j.get("run_attempt")==1])==1,"actual tag-only mutation job not proven")
    need(annotation.get("tag")==publication["tag"] and annotation.get("object",{}).get("type")=="commit" and annotation["object"].get("sha")==publication["source"] and annotation.get("message")==tag_annotation(tag_request,run["id"]),"immutable annotation receipt mismatch")
    need(time(tag_request["requested_at"])<=time(annotation["tagger"]["date"])<=time(run["updated_at"]),"tag chronology mismatch")

def source(admitted, tag_sha, pr, review, main_relation, runs, app_version, head_tree, source_tree):
    need(tag_sha == admitted["source"], "tag source mismatch")
    need(version(admitted["tag"]) == tuple(map(int,app_version.split("."))), "AppStream version mismatch")
    need(pr.get("number") == admitted["pr"] and pr.get("merged") is True and pr.get("user",{}).get("id")==5260595 and pr.get("user",{}).get("type")=="User", "source PR not owner-merged")
    need(pr.get("merge_commit_sha") == admitted["source"], "source is not exact merge")
    need(pr.get("head",{}).get("sha") == admitted["head"] and pr.get("base",{}).get("ref") == "main", "reviewed head/base mismatch")
    need(pr.get("base",{}).get("repo",{}).get("id") == 1520474093 and pr.get("head",{}).get("repo",{}).get("id") == 1520474093, "PR repository mismatch")
    need(source_tree == head_tree and re.fullmatch(SHA, source_tree), "merged tree differs from reviewed source")
    need(review.get("id") == admitted["review"] and review.get("commit_id") == admitted["head"], "review does not bind head")
    # Canonical independent direct review is separately verified by coordinator;
    # GitHub's shared authenticated account may record the exact verdict COMMENT.
    need(review.get("state") in ("APPROVED","COMMENTED") and review.get("user",{}).get("id") == 5260595 and review.get("user",{}).get("type")=="User", "review anchor invalid")
    need(review.get("body") == "PDesktop independent verdict: APPROVE\nHead: "+admitted["head"], "noncanonical or ambiguous review verdict")
    need(time(pr["merged_at"]) <= time(admitted["requested_at"]) and time(review["submitted_at"]) <= time(pr["merged_at"]), "review/merge ordering mismatch")
    need(main_relation == "identical", "first-store source must be the exact current reviewed control main")
    for name in WORKFLOWS:
        run = runs.get(name,{})
        need(run.get("id") == admitted[name] and run.get("name") == WORKFLOWS[name] and run.get("path")==WORKFLOW_PATHS[name] and run.get("run_attempt")==1, "required run mismatch")
        need(run.get("head_sha") == admitted["source"] and run.get("head_branch") == "main" and run.get("event") == "push", "required run not exact main")
        need(run.get("status") == "completed" and run.get("conclusion") == "success", "required run failed or missing")
        need(run.get("repository",{}).get("id") == 1520474093 and run.get("head_repository",{}).get("id") == 1520474093, "run repository mismatch")
        need(time(run["updated_at"]) <= time(admitted["requested_at"]), "request predates required evidence")

    for name,key in PR_WORKFLOWS.items():
        run=runs.get(name,{})
        need(run.get("id")==admitted[name] and run.get("name")==WORKFLOWS[key] and run.get("path")==WORKFLOW_PATHS[key] and run.get("run_attempt")==1,"required PR run mismatch")
        need(run.get("head_sha")==admitted["head"] and run.get("head_branch")==pr["head"]["ref"] and run.get("event")=="pull_request","required PR run not exact reviewed head")
        need(run.get("status")=="completed" and run.get("conclusion")=="success","required PR run failed or missing")
        need(run.get("repository",{}).get("id")==1520474093 and run.get("head_repository",{}).get("id")==1520474093,"PR CI repository mismatch")
        need(time(run["updated_at"])<=time(pr["merged_at"]),"PR CI not complete before merge")
        if run.get("pull_requests"):
            need(any(item.get("number")==admitted["pr"] for item in run["pull_requests"]),"PR CI association mismatch")

def prior(admitted, live):
    # live is derived only after authenticated HTTPS + pinned-certificate
    # signature validation; absent must mean exact 404 on receipt and signature.
    need(type(live) is dict, "unknown prior state")
    if live.get("state") == "absent":
        need(admitted["prior"] == "none", "first request prior mismatch")
        need(admitted["tag"] == FIRST_TAG, "initial test version mismatch")
        return
    need(live.get("state") == "verified", "prior receipt not verified")
    receipt=live.get("receipt",{})
    need(admitted["prior"] == live.get("sha256") and re.fullmatch(DIGEST,admitted["prior"]), "stale prior receipt")
    need(receipt.get("environment") == "test" and receipt.get("repository_id") == 1520474093, "prior receipt scope mismatch")
    need(receipt.get("tag") != admitted["tag"] and version(admitted["tag"]) > version(receipt["tag"]), "duplicate or non-increasing tag")
    need(positive(receipt.get("request_id")) and admitted["request_id"] > receipt["request_id"], "duplicate or replayed request")
    need(time(admitted["requested_at"]) > time(receipt["requested_at"]), "stale request")


def recovery_history(trust,repo,get):
    """Read-only evidence for exactly one failed pre-signing first-store attempt."""
    old=FAILED_FIRST
    need(trust.get("failed_first_store")==old and trust.get("first_store_version")==FIRST_TAG,"unassessed recovery")
    historical={**trust,"release_issue_number":old["pr"],"release_issue_id":old["issue_id"]}
    issue=get(f"/issues/{old['pr']}")
    tag_request=request(historical,repo,issue,get(f"/issues/comments/{old['tag_request']}"),old["tag_request"],old["tag"])
    publication=request(historical,repo,issue,get(f"/issues/comments/{old['publication_request']}"),old["publication_request"],old["tag"])
    need(publication["source"]==old["source"] and publication["tag_run"]==old["tag_run"] and publication["tag_request"]==old["tag_request"],"failed publication request differs")
    prior_pr=get(f"/pulls/{old['pr']}")
    need(prior_pr.get("number")==old["pr"] and prior_pr.get("merged") is True and actor(trust,prior_pr.get("user",{})) and prior_pr.get("merge_commit_sha")==old["source"] and prior_pr.get("base",{}).get("ref")=="main" and prior_pr.get("base",{}).get("repo",{}).get("id")==1520474093 and prior_pr.get("head",{}).get("repo",{}).get("id")==1520474093 and prior_pr.get("head",{}).get("sha")==publication["head"],"failed source PR differs")
    need(get("/releases?per_page=1")==[],"unexpected GitHub release record")
    ref=get("/git/ref/tags/"+old["tag"])
    need(ref.get("ref")=="refs/tags/"+old["tag"] and ref.get("object",{}).get("type")=="tag" and ref["object"].get("sha")==old["tag_object"],"failed immutable tag changed")
    annotation=get("/git/tags/"+old["tag_object"])
    tag_run=get(f"/actions/runs/{old['tag_run']}")
    tag_jobs=get(f"/actions/runs/{old['tag_run']}/jobs?per_page=100")
    need(tag_jobs.get("total_count",101)<=100,"historical tag job inventory unbounded")
    tag_history(publication,tag_request,tag_run,tag_jobs["jobs"],annotation)
    run=get(f"/actions/runs/{old['publication_run']}")
    need(run.get("id")==old["publication_run"] and run.get("path")==".github/workflows/test-store-release.yml" and run.get("event")=="issue_comment" and run.get("head_sha")==old["source"] and run.get("head_branch")=="main" and run.get("run_attempt")==1 and run.get("status")=="completed" and run.get("conclusion")=="failure" and run.get("actor",{}).get("id")==5260595 and run.get("repository",{}).get("id")==1520474093 and run.get("head_repository",{}).get("id")==1520474093 and run.get("display_title")==f"PDesktop test publication request {old['publication_request']}","failed publication run differs")
    need(time(publication["requested_at"])<=time(run["updated_at"]),"failed request chronology differs")
    jobs=get(f"/actions/runs/{old['publication_run']}/jobs?per_page=100")
    expected={"admit":"success","build":"failure","sign":"skipped","test":"skipped","revalidate":"skipped","deploy":"skipped","live":"skipped"}
    need(jobs.get("total_count")==len(expected) and len(jobs.get("jobs",[]))==len(expected),"failed run job inventory differs")
    for name,conclusion in expected.items():
        matches=[j for j in jobs["jobs"] if j.get("name")==name and j.get("conclusion")==conclusion and j.get("status")=="completed" and j.get("run_id")==old["publication_run"] and j.get("head_sha")==old["source"] and j.get("run_attempt")==1]
        need(len(matches)==1,"failed run stage differs: "+name)
        if name=="build": need(matches[0].get("id")==old["build_job"],"failed build job differs")
    return run["updated_at"]


def no_conflicting_publication(trust,get,exclude_run=None):
    """Bounded actual in-flight owner publication inventory, not unrelated comments."""
    anchors={f"https://api.github.com/repos/Izbhle/pdesktop/issues/{n}" for n in (FAILED_FIRST["pr"],trust["release_issue_number"])}
    for page in range(1,11):
        history=get(f"/actions/workflows/test-store-release.yml/runs?event=issue_comment&per_page=100&page={page}")
        need(history.get("total_count",1001)<=1000,"publication history exceeds bounded reconciliation")
        for run in history["workflow_runs"]:
            if run.get("id")==exclude_run or run.get("status")=="completed": continue
            if run.get("actor",{}).get("id")!=5260595 or run.get("event")!="issue_comment": continue
            title=run.get("display_title","")
            match=re.fullmatch(r"PDesktop test publication request ("+NUM+r")",title)
            need(match,"unreconciled owner publication run title")
            comment=get("/issues/comments/"+match[1])
            if not actor(trust,comment.get("user",{})) or comment.get("issue_url") not in anchors: continue
            if isinstance(comment.get("body"),str) and comment["body"].startswith("PDesktop test publication request v1"):
                raise Denied("conflicting in-flight first-store publication")
        if len(history["workflow_runs"])<100: return
