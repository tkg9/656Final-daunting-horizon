import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import SimpleTestCase

KEY = "not-a-real-key"
SCRIPT = settings.BASE_DIR / "scripts" / "promote.sh"
DEAD_URL = "http://127.0.0.1:9"
LIVE = '{"status": "live"}'
BUILDING = '{"status": "build_in_progress"}'

# Stands in for curl: answers from files in STUB_DIR and records each call, never the key.
STUB_CURL = f"""#!{sys.executable}
import os, sys
stub = os.environ["STUB_DIR"]
args = sys.argv[1:]
method = args[args.index("-X") + 1]
path = next(a for a in args if a.startswith("https://")).split("/v1", 1)[1]
header = sys.stdin.read()
notes = ["auth" if header.startswith("Authorization: Bearer ") else "noauth"]
if any(os.environ["RENDER_API_KEY"] in a for a in args):
    notes.append("key-in-args")
with open(os.path.join(stub, "calls"), "a") as f:
    f.write(" ".join([method, path, *notes]) + "\\n")
if method == "POST":
    name = "post"
elif "/deploys?" in path:
    name = "staging" if "srv-staging" in path else "production"
else:
    name = "statuses"
lines = open(os.path.join(stub, name)).read().splitlines()
if name == "statuses" and len(lines) > 1:
    open(os.path.join(stub, name), "w").write("\\n".join(lines[1:]) + "\\n")
if lines[0] == "FAIL":
    sys.exit("curl: (22) The requested URL returned error: 503")
print(lines[0])
"""


def run(command, **env):
    result = subprocess.run(command, env={"PATH": os.environ["PATH"], **env}, capture_output=True, text=True, timeout=120)
    assert KEY not in result.stdout + result.stderr
    return result


def git(cwd, *args):
    identity = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "t"), ("EMAIL", "t@example.invalid"))}
    command = ["git", "-c", "commit.gpgsign=false", *args]
    return subprocess.run(command, cwd=cwd, env={**os.environ, **identity}, check=True, capture_output=True, text=True).stdout.strip()


def deploys(*commit_and_status):
    return json.dumps([{"deploy": {"commit": {"id": commit}, "status": status}} for commit, status in commit_and_status])


class PromoteRefusalTests(SimpleTestCase):
    """Each case stops before the script touches git or the network."""

    def refused(self, result, message):
        self.assertEqual(result.returncode, 1)
        self.assertIn(message, result.stderr)

    def test_needs_a_commit(self):
        self.refused(run([SCRIPT], RENDER_API_KEY=KEY), "usage: scripts/promote.sh")

    def test_takes_one_commit(self):
        self.refused(run([SCRIPT, "abc", "def"], RENDER_API_KEY=KEY), "give one commit")

    def test_refuses_an_unknown_option(self):
        self.refused(run([SCRIPT, "--force", "abc"], RENDER_API_KEY=KEY), "unknown option --force")

    def test_needs_the_api_key(self):
        self.refused(run([SCRIPT, "abc"]), "RENDER_API_KEY is not set")

    def test_needs_the_production_service(self):
        self.refused(run([SCRIPT, "abc"], RENDER_API_KEY=KEY), "RENDER_PRODUCTION_SERVICE_ID is not set")

    def test_needs_the_staging_service_unless_rolling_back(self):
        result = run([SCRIPT, "abc"], RENDER_API_KEY=KEY, RENDER_PRODUCTION_SERVICE_ID="srv-x")
        self.refused(result, "RENDER_STAGING_SERVICE_ID is not set")

    def test_refuses_to_run_traced_because_that_would_print_the_key(self):
        result = run(["bash", "-x", SCRIPT, "abc"], RENDER_API_KEY=KEY, RENDER_PRODUCTION_SERVICE_ID="srv-x")
        self.refused(result, "run without tracing")


class PromoteFlowTests(StaticLiveServerTestCase):
    """The whole script in a throwaway repository, with a stand-in for curl and this app as both sites."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.tmp)
        origin = cls.tmp / "origin"
        origin.mkdir()
        git(origin, "init", "-q", "-b", "main")
        git(origin, "commit", "-q", "--allow-empty", "-m", "first")
        cls.old = git(origin, "rev-parse", "HEAD")
        git(origin, "commit", "-q", "--allow-empty", "-m", "second")
        cls.sha = git(origin, "rev-parse", "HEAD")
        cls.work = cls.tmp / "work"
        git(cls.tmp, "clone", "-q", str(origin), "work")
        git(cls.work, "checkout", "-q", "-b", "side")
        git(cls.work, "commit", "-q", "--allow-empty", "-m", "not on main")
        cls.side = git(cls.work, "rev-parse", "HEAD")
        (cls.work / "scripts").mkdir()
        for name in ("promote.sh", "site_smoke.py"):
            shutil.copy(SCRIPT.parent / name, cls.work / "scripts" / name)
        (cls.tmp / "bin").mkdir()
        curl = cls.tmp / "bin" / "curl"
        curl.write_text(STUB_CURL)
        curl.chmod(0o755)

    def promote(self, *args, staging=None, production=None, post='{"id": "dep-9"}', statuses=(LIVE,), **env):
        self.stub = Path(tempfile.mkdtemp(dir=self.tmp))
        answers = {
            "staging": staging or deploys((self.sha, "live")),
            "production": production or deploys((self.old, "live")),
            "post": post,
            "statuses": "\n".join(statuses),
        }
        for name, text in answers.items():
            (self.stub / name).write_text(text + "\n")
        defaults = {
            "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}",
            "RENDER_API_KEY": KEY,
            "RENDER_PRODUCTION_SERVICE_ID": "srv-production",
            "RENDER_STAGING_SERVICE_ID": "srv-staging",
            "STUB_DIR": str(self.stub),
            "STAGING_URL": DEAD_URL,
            "PRODUCTION_URL": DEAD_URL,
            "POLL_SECONDS": "0",
        }
        return run([self.work / "scripts" / "promote.sh", *args], **{**defaults, **env})

    def calls(self):
        log = self.stub / "calls"
        return log.read_text().splitlines() if log.exists() else []

    def refused_before_the_deploy(self, result, message):
        self.assertEqual(result.returncode, 1)
        self.assertIn(message, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse([call for call in self.calls() if call.startswith("POST")])

    def test_promotes_after_staging_passes_and_checks_production(self):
        result = self.promote(
            self.sha, statuses=("not json", BUILDING, "FAIL", LIVE),
            STAGING_URL=self.live_server_url, PRODUCTION_URL=self.live_server_url,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for line in (
            "Staging is serving this commit. Checking staging.",
            f"Production is on {self.old}.",
            "Deploy dep-9 started on production.",
            "Deploy dep-9 is live. Checking production.",
            f"Production is live on {self.sha} and passed the smoke check.",
        ):
            self.assertIn(line, result.stdout)
        self.assertEqual(result.stdout.count("PASS public /login/"), 2)
        calls = self.calls()
        self.assertEqual([call for call in calls if call.startswith("POST")], ["POST /services/srv-production/deploys auth"])
        self.assertEqual(len([call for call in calls if call.startswith("GET /services/srv-production/deploys/dep-9")]), 4)
        self.assertTrue(all(call.endswith(" auth") for call in calls), calls)

    def test_refuses_a_commit_that_is_not_on_main(self):
        self.refused_before_the_deploy(self.promote(self.side), f"{self.side} is not on main")
        self.assertEqual(self.calls(), [])

    def test_refuses_something_that_is_not_a_commit(self):
        self.refused_before_the_deploy(self.promote("zzzzzzz"), "zzzzzzz is not a commit in this repository")

    def test_refuses_when_staging_is_serving_another_commit(self):
        staging = deploys((self.sha, "build_in_progress"), (self.old, "live"))
        self.refused_before_the_deploy(self.promote(self.sha, staging=staging), f"staging is serving {self.old}, not {self.sha}")

    def test_refuses_when_staging_has_no_live_deploy(self):
        self.refused_before_the_deploy(self.promote(self.sha, staging="[]"), "staging is serving nothing")

    def test_refuses_when_the_staging_check_fails(self):
        result = self.promote(self.sha)
        self.refused_before_the_deploy(result, "the staging smoke check failed; production was not touched")

    def test_refuses_when_render_cannot_be_read(self):
        for answer in ("FAIL", "<html>", '{"message": "unauthorized"}'):
            with self.subTest(answer=answer):
                result = self.promote(self.sha, staging=answer)
                self.refused_before_the_deploy(result, "could not read staging's deploys from Render; production was not touched")
        result = self.promote("--rollback", self.old, production="FAIL")
        self.refused_before_the_deploy(result, "could not read production's deploys from Render; production was not touched")

    def test_dry_run_does_every_check_and_stops_before_the_deploy(self):
        result = self.promote("--dry-run", self.sha, STAGING_URL=self.live_server_url)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Dry run: every check passed. Production was not touched.", result.stdout)
        self.assertFalse([call for call in self.calls() if call.startswith("POST")])

    def test_rollback_skips_staging_and_names_the_commit_to_go_back_to_when_production_fails_its_check(self):
        result = self.promote("--rollback", self.old, production=deploys((self.sha, "live")))
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"production is on {self.old} but its smoke check failed", result.stderr)
        self.assertIn(f"scripts/promote.sh --rollback {self.sha}", result.stderr)
        self.assertFalse([call for call in self.calls() if "srv-staging" in call])

    def test_a_failed_build_says_what_production_is_still_on(self):
        result = self.promote("--rollback", self.sha, statuses=(BUILDING, '{"status": "build_failed"}'))
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"deploy dep-9 ended as build_failed; production is still on {self.old}", result.stderr)

    def test_gives_up_when_the_deploy_does_not_finish_in_time(self):
        result = self.promote("--rollback", self.sha, statuses=(BUILDING,), WAIT_SECONDS="0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("deploy dep-9 is still build_in_progress after 0 seconds", result.stderr)

    def test_an_unconfirmed_deploy_says_it_may_have_started(self):
        for answer in ("FAIL", "not json"):
            with self.subTest(answer=answer):
                result = self.promote("--rollback", self.sha, post=answer)
                self.assertEqual(result.returncode, 1)
                self.assertIn("Render did not confirm the deploy. It may have started", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
