# SPDX-License-Identifier: GPL-3.0-or-later
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from test_store_gate import *
from test_store_artifact import inventory,archive,extract,validate_shape,normalize_local_repo

ROOT=Path(__file__).resolve().parents[1]
TRUST=json.loads((ROOT/"release/test-store-trust.json").read_text())
BODY="\n".join(("PDesktop test tag request v1","Tag: v0.1.1","Source: "+"a"*40,"PR: 99","Review: 123","Head: "+"b"*40,"Ordinary: 31","Security: 32","Signed-proof: 33","Release-validation: 34","PR-Ordinary: 41","PR-Security: 42","PR-Signed-proof: 43","PR-Release-validation: 44","Prior-receipt: none"))
AT="2027-01-01T22:00:00Z"
EARLIER="2027-01-01T21:00:00Z"

class GateTests(unittest.TestCase):
    def setUp(self):
        # Synthetic unit fixtures only; no durable identity, cert or live requests.
        self.trust={**TRUST,"release_issue_id":1234,"release_issue_number":99,"enabled":True}
        self.repo={"id":1520474093,"owner":{"id":5260595},"full_name":"Izbhle/pdesktop","default_branch":"main"}
        self.actor={"type":"User","id":5260595}
        url="https://api.github.com/repos/Izbhle/pdesktop/issues/99"
        self.issue={"id":1234,"number":99,"state":"closed","url":url,"user":self.actor,"pull_request":{"url":"https://api.github.com/repos/Izbhle/pdesktop/pulls/99","merged_at":EARLIER}}
        self.comment={"id":1000,"issue_url":url,"user":self.actor,"author_association":"OWNER","created_at":AT,"updated_at":AT,"body":BODY}
        self.admitted=request(self.trust,self.repo,self.issue,self.comment,1000)
        self.pr={"number":99,"user":self.actor,"merged":True,"merge_commit_sha":"a"*40,"head":{"sha":"b"*40,"ref":"feature/synthetic","repo":{"id":1520474093}},"base":{"ref":"main","repo":{"id":1520474093}},"merged_at":EARLIER}
        self.review={"id":123,"commit_id":"b"*40,"state":"COMMENTED","user":self.actor,"body":"PDesktop independent verdict: APPROVE\nHead: "+"b"*40,"submitted_at":EARLIER}
        self.runs={key:{"id":self.admitted[key],"name":name,"path":WORKFLOW_PATHS[key],"run_attempt":1,"head_sha":"a"*40,"head_branch":"main","event":"push","status":"completed","conclusion":"success","repository":{"id":1520474093},"head_repository":{"id":1520474093},"updated_at":EARLIER} for key,name in WORKFLOWS.items()}
        self.runs.update({name:{**self.runs[key],"id":self.admitted[name],"head_sha":"b"*40,"head_branch":"feature/synthetic","event":"pull_request","pull_requests":[{"number":99}]} for name,key in PR_WORKFLOWS.items()})
    def assert_source(self):
        source(self.admitted,"a"*40,self.pr,self.review,"identical",self.runs,"0.1.1","c"*40,"c"*40)
    def test_inert_exact_default(self):
        with self.assertRaisesRegex(Denied,"disabled"): require_enabled({**TRUST,"enabled":False})
        if TRUST["enabled"]:
            require_enabled(TRUST)
        else:
            with self.assertRaises(Denied): require_enabled(TRUST)
        self.assertEqual(TRUST["release_issue_number"],23)
        self.assertEqual(TRUST["release_issue_id"],7439711408)
        self.assertEqual(TRUST["initial_pages_absence_verified"],TRUST["enabled"])
        self.assertEqual(TRUST["expected_test_url"],"https://izbhle.github.io/pdesktop/")
    def test_valid_synthetic_request_and_source(self):
        self.assert_source()
        prior(self.admitted,{"state":"absent"})
    def test_bad_grammar(self):
        for body in (BODY.replace("v0.1.1","v0.1.0"),BODY.replace("v0.1.1","v0.1.2"),BODY+"\n",BODY+"\nrun now",BODY.replace("v0.1.1","v0.1.1-rc.1"),BODY.replace("v0.1.1","v00.1.1"),BODY.replace("PR: 99","PR: -19"),BODY.replace("Source: "+"a"*40,"Source: $(echo bad)")):
            with self.subTest(body=body),self.assertRaises(Denied): parse(body)
    def test_wrong_owner_and_edited_comment(self):
        for patch in ({"user":{"id":999,"type":"User"}},{"user":{"id":5260595,"type":"Bot"}},{"updated_at":"2027-01-01T22:00:01Z"},{"issue_url":"https://api.github.com/repos/Izbhle/pdesktop/issues/98"},{"id":1001}):
            with self.subTest(patch=patch),self.assertRaises(Denied): request(self.trust,self.repo,self.issue,{**self.comment,**patch},1000)
    def test_wrong_repo_and_issue(self):
        for repo,issue in (({**self.repo,"id":2},self.issue),(self.repo,{**self.issue,"id":8}),(self.repo,{**self.issue,"pull_request":{}}),(self.repo,{**self.issue,"state":"open"})):
            with self.assertRaises(Denied): request(self.trust,repo,issue,self.comment,1000)
    def test_tag_and_tree(self):
        for tag,tree,relation in (("d"*40,"c"*40,"identical"),("a"*40,"d"*40,"identical"),("a"*40,"c"*40,"diverged"),("a"*40,"c"*40,"ahead")):
            with self.assertRaises(Denied): source(self.admitted,tag,self.pr,self.review,relation,self.runs,"0.1.1","c"*40,tree)
    def test_review_and_ci(self):
        for rev in ({**self.review,"body":"REQUEST CHANGES"},{**self.review,"body":"I cannot APPROVE"},{**self.review,"body":"PDesktop independent verdict: APPROVE\nHead: "+"a"*40},{"id":123,"commit_id":"e"*40,"state":"APPROVED","user":self.actor,"body":"APPROVE"}):
            with self.assertRaises(Denied): source(self.admitted,"a"*40,self.pr,rev,"identical",self.runs,"0.1.1","c"*40,"c"*40)
        for key in (*WORKFLOWS,*PR_WORKFLOWS):
            for patch in ({"conclusion":"failure"},{"run_attempt":2},{"path":"wrong.yml"},{"head_sha":"e"*40},{"event":"wrong_event"},{"updated_at":"2027-01-02T00:00:00Z"}):
                runs=copy.deepcopy(self.runs);runs[key].update(patch)
                with self.assertRaises(Denied): source(self.admitted,"a"*40,self.pr,self.review,"identical",runs,"0.1.1","c"*40,"c"*40)
    def test_stale_replay_and_prior(self):
        receipt={"tag":"v0.0.9","environment":"test","repository_id":1520474093,"request_id":999,"requested_at":EARLIER}
        live={"state":"verified","sha256":"d"*64,"receipt":receipt}
        with self.assertRaises(Denied): prior(self.admitted,live)
        admitted={**self.admitted,"prior":"d"*64}
        prior(admitted,live)
        for patch in ({"tag":"v0.1.1"},{"request_id":1000},{"requested_at":AT},{"environment":"production"}):
            with self.assertRaises(Denied): prior(admitted,{**live,"receipt":{**receipt,**patch}})
        with self.assertRaises(Denied): prior(self.admitted,{"state":"unknown"})
        with self.assertRaises(Denied): prior(admitted,{"state":"absent"})
    def test_inert_workflow_shape(self):
        for filename,expected in (("test-store-release.yml",["admit","build","sign","test","revalidate","deploy","live"]),("test-store-tag.yml",["admit","create-tag"])):
            text=(ROOT/".github/workflows"/filename).read_text()
            for forbidden in ("pull_request_target","workflow_dispatch:","push:","pull_request:"):
                self.assertNotIn(forbidden,text)
            self.assertIn("  issue_comment:\n    types: [created]",text)
            jobs=re.findall(r"^  ([a-z-]+):\n    if: \$\{\{ (.*?) \}\}$",text,re.M)
            self.assertEqual([name for name,_ in jobs],expected)
            if TRUST["enabled"]:
                gate=jobs[0][1]
                for required in ("github.event.action == 'created'","github.event.repository.id == 1520474093","github.event.issue.number == 23","github.event.issue.id == 7439711408","github.event.issue.pull_request != null","github.event.issue.state == 'closed'","github.event.comment.user.id == 5260595","github.event.sender.id == 5260595","github.event.comment.author_association == 'OWNER'","github.event.comment.created_at == github.event.comment.updated_at","github.ref == 'refs/heads/main'","github.run_attempt == 1"):
                    self.assertIn(required,gate)
                self.assertEqual(gate+" && 'pdesktop-test-store-release' || format('pdesktop-nonrelease-{0}', github.run_id)",re.search(r"^  group: \$\{\{ (.*?) \}\}$",text,re.M).group(1))
                self.assertTrue(all(expr=="success()" for _,expr in jobs[1:]))
            else:
                self.assertTrue(all(expr=="false" for _,expr in jobs))
            self.assertIn("cancel-in-progress: false",text)
            self.assertIn("&& 'pdesktop-test-store-release' || format('pdesktop-nonrelease-{0}', github.run_id)",text)
            self.assertIn("github.event.issue.id == 7439711408",text)
            self.assertIn("github.event.issue.number == 23",text)
            self.assertIn("github.event.sender.id == 5260595",text)
            self.assertIn("startsWith(github.event.comment.body, 'PDesktop test "+("tag" if filename=="test-store-tag.yml" else "publication")+" request v1')",text)
            for line in text.splitlines():
                if "uses: " in line: self.assertRegex(line,r"uses: actions/[a-z-]+@[0-9a-f]{40}(?: |$)")
            if filename=="test-store-tag.yml":
                self.assertNotIn("secrets.",text)
                self.assertNotIn("pages: write",text)
                self.assertNotIn("id-token: write",text)
                self.assertEqual(text.count("contents: write"),1)
            else:
                self.assertEqual(text.count("secrets."),2)
                self.assertIn("environment: pdesktop-test-signing",text)
                self.assertEqual(text.count("pages: write"),1)
                self.assertEqual(text.count("id-token: write"),1)
                self.assertNotIn("contents: write",text)
    def test_conversation_event_and_distinct_publication(self):
        payload={"action":"created","sender":self.actor,"repository":self.repo,"issue":self.issue,"comment":self.comment}
        event(self.trust,payload,"tag",1000,self.comment)
        for patch in ({"action":"edited"},{"sender":{"type":"User","id":9}},{"issue":{**self.issue,"pull_request":None}},{"comment":{**self.comment,"body":"changed"}}):
            with self.assertRaises(Denied): event(self.trust,{**payload,**patch},"tag",1000,self.comment)
        with self.assertRaises(Denied): event(self.trust,payload,"publication",1000,self.comment)
        publication_body=BODY.replace("test tag request","test publication request")+"\nTag-request: 1000\nTag-run: 4000"
        self.assertEqual(parse(publication_body)["kind"],"publication")
        with self.assertRaises(Denied): parse(BODY+"\nTag-request: 1000\nTag-run: 4000")
        with self.assertRaises(Denied): parse(BODY.replace("test tag request","test publication request"))
    def test_tag_history_and_replay(self):
        publication={**parse(BODY.replace("test tag request","test publication request")+"\nTag-request: 1000\nTag-run: 4000"),"request_id":1001,"requested_at":"2027-01-01T22:10:00Z"}
        run={"id":4000,"path":".github/workflows/test-store-tag.yml","event":"issue_comment","head_sha":"a"*40,"head_branch":"main","run_attempt":1,"status":"completed","conclusion":"success","actor":{"id":5260595},"repository":{"id":1520474093},"head_repository":{"id":1520474093},"display_title":"PDesktop test tag request 1000","updated_at":"2027-01-01T22:02:00Z"}
        jobs=[{"name":"create-tag","conclusion":"success","status":"completed","run_id":4000,"head_sha":"a"*40,"run_attempt":1}]
        annotation={"tag":"v0.1.1","object":{"type":"commit","sha":"a"*40},"message":tag_annotation(self.admitted,4000),"tagger":{"date":"2027-01-01T22:01:00Z"}}
        tag_history(publication,self.admitted,run,jobs,annotation)
        for patch in ({"request_id":1000},{"source":"e"*40},{"tag_run":4001},{"tag_request":999}):
            with self.assertRaises(Denied): tag_history({**publication,**patch},self.admitted,run,jobs,annotation)
        with self.assertRaises(Denied): tag_history(publication,self.admitted,{**run,"run_attempt":2},jobs,annotation)
        with self.assertRaises(Denied): tag_history(publication,self.admitted,run,[{**jobs[0],"conclusion":"skipped"}],annotation)
        with self.assertRaises(Denied): tag_history(publication,self.admitted,run,jobs,{**annotation,"message":"arbitrary"})
    def test_tag_only_mutation_positive_and_races(self):
        from test_store_tag import create_immutable_tag
        sha="a"*40; annotation="c"*40; tag="v0.1.1"; message="synthetic"
        def simulate(mode):
            writes=[]; reads=0; absences=0
            def get(path):
                nonlocal reads
                if path=="/branches/main":
                    reads+=1
                    return {"commit":{"sha":("b"*40 if mode=="main-race" and reads==2 else sha)}}
                if path=="/git/ref/tags/"+tag: return {"ref":"refs/tags/"+tag,"object":{"type":"tag","sha":annotation}}
                if path=="/git/tags/"+annotation: return {"tag":tag,"message":message,"object":{"type":"commit","sha":sha}}
                raise AssertionError(path)
            def absent():
                nonlocal absences
                absences+=1
                return not (mode=="existing" or mode=="ref-race" and absences==2)
            def post(path,value):
                writes.append(path)
                if path=="/git/tags": return {"sha":annotation}
                if mode=="uncertain": raise RuntimeError("synthetic transport loss")
                return {"ref":"refs/tags/"+tag,"object":{"sha":annotation}}
            if mode=="pass":
                self.assertEqual(create_immutable_tag(get,post,absent,sha,tag,message,AT),annotation)
                self.assertEqual(writes,["/git/tags","/git/refs"])
            else:
                with self.assertRaises((Denied,RuntimeError)): create_immutable_tag(get,post,absent,sha,tag,message,AT)
                self.assertEqual(writes,[] if mode=="existing" else ["/git/tags","/git/refs"] if mode=="uncertain" else ["/git/tags"])
        for mode in ("pass","existing","main-race","ref-race","uncertain"): simulate(mode)
    def test_archive_roundtrip_and_rejections(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"source"; root.mkdir(); (root/"payload").write_text("synthetic")
            packed=Path(tmp)/"archive.tar.gz"; sha=archive(root,packed)
            self.assertEqual(extract(packed,Path(tmp)/"dest",sha),inventory(root))
            with self.assertRaises(Denied): extract(packed,Path(tmp)/"bad","e"*64)
            (root/"link").symlink_to("payload")
            with self.assertRaises(Denied): inventory(root)
    def test_transfer_shape_rejects_unexpected_and_remote_config(self):
        # Synthetic structure (not a functioning repository/signature).
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"transfer"; repo=root/"repo"; repo.mkdir(parents=True)
            commit="a"*64
            ref=repo/"refs/heads/app/io.github.izbhle.pdesktop.Dev/x86_64/test"
            ref.parent.mkdir(parents=True); ref.write_text(commit+"\n")
            obj=repo/"objects/aa"/("a"*62+".commit")
            obj.parent.mkdir(parents=True); obj.write_text("synthetic")
            (repo/"summary").write_text("synthetic"); (repo/"summary.idx").write_text("synthetic")
            config=repo/"config"; config.write_text("[core]\nrepo_version=1\nmode=archive-z2\n")
            (root/"payload.json").write_text("{}"); (root/"build.json").write_text("{}")
            self.assertEqual(validate_shape(root,"transfer"),commit)
            from test_store_artifact import restore_local_repo_dirs
            before=inventory(repo)
            restore_local_repo_dirs(repo)
            self.assertEqual(inventory(repo),before)
            (repo/"refs/remotes/foreign").write_text("unexpected")
            with self.assertRaises(Denied): restore_local_repo_dirs(repo)
            (repo/"refs/remotes/foreign").unlink()
            (repo/".lock").touch()
            normalize_local_repo(repo)
            self.assertFalse((repo/".lock").exists())
            (repo/".lock").write_text("unexpected")
            with self.assertRaises(Denied): normalize_local_repo(repo)
            (repo/".lock").unlink()
            cache=repo/"uncompressed-objects-cache"/"aa"
            cache.mkdir(parents=True)
            cached=cache/("b"*62+".file")
            cached.write_text("synthetic local cache")
            badcache=cache/"unexpected"
            badcache.symlink_to(cached)
            with self.assertRaises(Denied): normalize_local_repo(repo)
            self.assertTrue(cached.exists())
            badcache.unlink()
            normalize_local_repo(repo)
            self.assertFalse(cache.exists())
            self.assertEqual(validate_shape(root,"transfer"),commit)
            (repo/"unexpected.txt").write_text("synthetic")
            with self.assertRaises(Denied): validate_shape(root,"transfer")
            (repo/"unexpected.txt").unlink()
            (root/"unexpected.txt").write_text("synthetic")
            with self.assertRaises(Denied): validate_shape(root,"transfer")
            (root/"unexpected.txt").unlink()
            config.write_text("[core]\nrepo_version=1\nmode=archive-z2\n[remote \"unknown\"]\nurl=https://example.invalid\n")
            with self.assertRaises(Denied): validate_shape(root,"transfer")
    def test_failed_first_store_history_is_exact_and_pre_signing(self):
        old=FAILED_FIRST
        historical={**self.issue,"id":old["issue_id"],"number":old["pr"],"url":"https://api.github.com/repos/Izbhle/pdesktop/issues/22","pull_request":{"url":"https://api.github.com/repos/Izbhle/pdesktop/pulls/22","merged_at":EARLIER}}
        body=BODY.replace("Tag: v0.1.1","Tag: v0.1.0").replace("Source: "+"a"*40,"Source: "+old["source"]).replace("PR: 99","PR: 22")
        tag_comment={**self.comment,"id":old["tag_request"],"issue_url":historical["url"],"body":body}
        pub_body=body.replace("test tag request","test publication request")+f"\nTag-request: {old['tag_request']}\nTag-run: {old['tag_run']}"
        pub_comment={**tag_comment,"id":old["publication_request"],"body":pub_body,"created_at":"2027-01-01T22:10:00Z","updated_at":"2027-01-01T22:10:00Z"}
        run={"id":old["tag_run"],"path":".github/workflows/test-store-tag.yml","event":"issue_comment","head_sha":old["source"],"head_branch":"main","run_attempt":1,"status":"completed","conclusion":"success","actor":self.actor,"repository":{"id":1520474093},"head_repository":{"id":1520474093},"display_title":f"PDesktop test tag request {old['tag_request']}","updated_at":"2027-01-01T22:02:00Z"}
        common={"status":"completed","head_sha":old["source"],"run_attempt":1}
        tag_job={**common,"name":"create-tag","conclusion":"success","run_id":old["tag_run"]}
        tag_admitted=request({**TRUST,"release_issue_id":old["issue_id"],"release_issue_number":old["pr"]},self.repo,historical,tag_comment,old["tag_request"],old["tag"])
        pub_run={**run,"id":old["publication_run"],"path":".github/workflows/test-store-release.yml","conclusion":"failure","display_title":f"PDesktop test publication request {old['publication_request']}","updated_at":"2027-01-01T22:20:00Z"}
        jobs=[{**common,"id":old["build_job"] if name=="build" else 101+i,"name":name,"conclusion":conclusion,"run_id":old["publication_run"]} for i,(name,conclusion) in enumerate((("admit","success"),("build","failure"),("sign","skipped"),("test","skipped"),("revalidate","skipped"),("deploy","skipped"),("live","skipped")))]
        paths={
            "/issues/22":historical,
            f"/issues/comments/{old['tag_request']}":tag_comment,
            f"/issues/comments/{old['publication_request']}":pub_comment,
            "/pulls/22":{**self.pr,"number":22,"merge_commit_sha":old["source"]},
            "/releases?per_page=1":[],
            "/git/ref/tags/v0.1.0":{"ref":"refs/tags/v0.1.0","object":{"type":"tag","sha":old["tag_object"]}},
            f"/git/tags/{old['tag_object']}":{"tag":"v0.1.0","object":{"type":"commit","sha":old["source"]},"message":tag_annotation(tag_admitted,old["tag_run"]),"tagger":{"date":"2027-01-01T22:01:00Z"}},
            f"/actions/runs/{old['tag_run']}":run,
            f"/actions/runs/{old['tag_run']}/jobs?per_page=100":{"total_count":1,"jobs":[tag_job]},
            f"/actions/runs/{old['publication_run']}":pub_run,
            f"/actions/runs/{old['publication_run']}/jobs?per_page=100":{"total_count":7,"jobs":jobs},
        }
        self.assertEqual(recovery_history(TRUST,self.repo,paths.__getitem__),pub_run["updated_at"])
        for path,patch in (("/git/ref/tags/v0.1.0",{"object":{"type":"tag","sha":"e"*40}}),(f"/actions/runs/{old['publication_run']}",{"conclusion":"success"}),(f"/actions/runs/{old['publication_run']}",{"run_attempt":2}),(f"/issues/comments/{old['publication_request']}",{"updated_at":"2027-01-01T22:11:00Z"}),(f"/actions/runs/{old['publication_run']}/jobs?per_page=100",{"jobs":[{**j,"conclusion":"success"} if j["name"]=="sign" else j for j in jobs]})):
            with self.assertRaises(Denied):
                recovery_history(TRUST,self.repo,{**paths,path:{**paths[path],**patch}}.__getitem__)
    def test_conflicting_publication_inventory(self):
        run={"id":123,"actor":self.actor,"status":"in_progress","event":"issue_comment","display_title":"PDesktop test publication request 456"}
        comment={**self.comment,"issue_url":"https://api.github.com/repos/Izbhle/pdesktop/issues/23","body":"PDesktop test publication request v1"}
        def simulate(r,c):
            return lambda path: {"total_count":1,"workflow_runs":[r]} if path.startswith("/actions/") else c
        with self.assertRaises(Denied): no_conflicting_publication(TRUST,simulate(run,comment))
        no_conflicting_publication(TRUST,simulate(run,comment),123)
        no_conflicting_publication(TRUST,simulate({**run,"status":"completed"},comment))
        no_conflicting_publication(TRUST,simulate(run,{**comment,"body":"PDesktop test tag request v1"}))
        no_conflicting_publication(TRUST,simulate(run,{**comment,"issue_url":"https://api.github.com/repos/Izbhle/pdesktop/issues/21"}))
    def test_shared_actual_build_path(self):
        for workflow in ("test-store-release.yml","signed-local.yml"):
            self.assertIn("bash scripts/install-test-store-build-tools.sh",(ROOT/".github/workflows"/workflow).read_text())
        self.assertIn("elfutils",(ROOT/"scripts/install-test-store-build-tools.sh").read_text())
        for path in ("release/test-store-build.sh","scripts/verify-signed-local.sh"):
            self.assertIn("bash release/test-store-build-payload.sh",(ROOT/path).read_text())
        proof=(ROOT/"scripts/verify-signed-local.sh").read_text()
        self.assertIn("Actual publisher unsigned commit signed without modification",proof)
        self.assertNotIn("flatpak-builder --user",proof)
    def test_release_helper_import_keeps_checkout_clean(self):
        import subprocess,os,shutil
        for path in ("test-store-build.sh","test-store-sign.sh","test-store-test.sh"):
            script=(ROOT/"release"/path).read_text()
            self.assertLess(script.index("export PYTHONDONTWRITEBYTECODE=1"),script.index("from test_store_gate import require_enabled"))
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copyfile(ROOT/"release"/"test_store_gate.py",Path(tmp)/"test_store_gate.py")
            subprocess.run(["python3","-c","import test_store_gate"],cwd=tmp,env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1"},check=True)
            self.assertEqual([p.name for p in Path(tmp).iterdir()],["test_store_gate.py"])
    def test_no_privileged_pr_context(self):
        import subprocess,os
        env={**os.environ,"GITHUB_EVENT_NAME":"pull_request","GITHUB_REF":"refs/pull/23/merge","GITHUB_ACTOR_ID":"5260595","GITHUB_RUN_ATTEMPT":"1","GITHUB_ACTIONS":"true"}
        for path in ("test_store_admit.py","test_store_tag.py"):
            p=subprocess.run(["python3",str(ROOT/"release"/path)],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            self.assertNotEqual(p.returncode,0)
            self.assertRegex(p.stderr,"disabled|only trusted main|tag-only trusted first attempt")
        for path in ("test-store-build.sh","test-store-sign.sh","test-store-test.sh"):
            p=subprocess.run(["bash",str(ROOT/"release"/path)],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            self.assertNotEqual(p.returncode,0)
    def test_public_pin_is_all_or_none(self):
        pins=[TRUST.get(k) for k in ("public_certificate","primary_fingerprint","signing_subkey_fingerprint","public_certificate_sha256")]
        self.assertTrue(all(x is None for x in pins) or all(x is not None for x in pins))
        if all(x is not None for x in pins):
            from test_store_public import validate_public
            with tempfile.TemporaryDirectory() as home:
                validate_public(TRUST,ROOT/TRUST["public_certificate"],home)

if __name__=="__main__": unittest.main()
