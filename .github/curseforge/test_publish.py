"""Exercise the pipeline with a synthetic JAR and no network access."""
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import datetime, timezone
from email.parser import BytesParser
from email.policy import default
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import publish as p


SHA = "1" * 40
PROJECT = "1915970"
RAW = dict(id=12, tag_name="v1.2.3", target_commitish=SHA)
REC = {**RAW, "draft": False, "prerelease": False}
EVENT = dict(action="published", release=REC)
NAMES = ["26.1.2", "NeoForge", "Client", "Java 25"]
GROUPS = [dict(id=10, slug="minecraft-26-1"), dict(id=20, slug="modloader"),
          dict(id=30, slug="environment"), dict(id=40, slug="java"),
          dict(id=50, slug="addons"), dict(id=60, slug="minecraft-26-snapshots")]
CATALOGUE = [dict(name=name, id=i, gameVersionTypeID=i * 10) for i, name in enumerate(NAMES, 1)]


def fixture(mod="evolution2_ukrainian", version="1.2.3", side="CLIENT", classes=(69,)):
    manifest = f'[[mods]]\nmodId="{mod}"\nversion="{version}"\n'
    for key, value in [("minecraft", "26.1.2"), ("neoforge", "26.1.2.130"),
                       ("ftblibrary", "26.1.2.13"), ("ftbquests", "26.1.2.10")]:
        manifest += (f'[[dependencies.evolution2_ukrainian]]\nmodId="{key}"\n'
                     f'type="required"\nside="{side}"\nversionRange="[{value}]"\n')
    buf = io.BytesIO()
    with ZipFile(buf, "w") as jar:
        jar.writestr("META-INF/neoforge.mods.toml", manifest)
        for i, level in enumerate(classes):
            jar.writestr(f"ua/evolution2/ukrainian/Test{i}.class",
                         b"\xca\xfe\xba\xbe\0\0" + level.to_bytes(2, "big"))
    data = buf.getvalue()
    return p.releases.Release("1.2.3", "1.13.2", "26.1.2", "26.1.2.130",
                              datetime.now(timezone.utc), len(data), hashlib.sha256(data).hexdigest(),
                              ("Виправлено підказку.",), False), data


class Guards(unittest.TestCase):
    def test_only_the_localization_project(self):
        for value in ("", "1731757", "10534806", "1915971", PROJECT):
            with patch.dict(os.environ, CURSEFORGE_PROJECT_ID=value):
                if value == PROJECT:
                    self.assertEqual(p.project_id(), PROJECT)
                else:
                    self.assertRaises(p.ValidationError, p.project_id)

    def test_only_matching_stable_publication(self):
        p.release_target(RAW, EVENT, "refs/tags/v1.2.3", SHA)
        for change in (dict(draft=True), dict(prerelease=True), dict(id=13), dict(tag_name="v1.2.4")):
            event = dict(EVENT, release={**REC, **change})
            self.assertRaises(p.ValidationError, p.release_target, RAW, event, "refs/tags/v1.2.3", SHA)
        for event, ref, sha in ((dict(EVENT, action="edited"), "refs/tags/v1.2.3", SHA),
                                (EVENT, "refs/heads/main", SHA), (EVENT, "refs/tags/v1.2.3", "2" * 40)):
            self.assertRaises(p.ValidationError, p.release_target, RAW, event, ref, sha)

    def test_no_backfill_of_manual_upload(self):
        for tag in ("v0.3.24", "v0.3.1"):
            self.assertRaises(p.ValidationError, p.release_target, dict(RAW, tag_name=tag),
                              dict(EVENT, release=dict(REC, tag_name=tag)), "refs/tags/" + tag, SHA)

    def test_verify_asset_and_client_compatibility(self):
        release, data = fixture()
        deps, java = p.verify_jar(release, data)
        self.assertEqual(java, 25)
        self.assertEqual(deps, {"ftblibrary": "[26.1.2.13]", "ftbquests": "[26.1.2.10]"})
        for bad in (data[:-1], b"x" + data[1:]):
            self.assertRaises(p.ValidationError, p.verify_jar, release, bad)
        for change in (dict(mod="other"), dict(version="1.0.0"), dict(side="BOTH"),
                       dict(classes=()), dict(classes=(68, 69))):
            self.assertRaises(p.ValidationError, p.verify_jar, *fixture(**change))
        for change in (dict(loader="26.1.2.0"), dict(minecraft="0.0.0")):
            self.assertRaises(p.ValidationError, p.verify_jar, replace(release, **change), data)
        for change in (dict(changes=()), dict(warning=True), dict(changes=("https://example.org/",))):
            self.assertRaises(p.ValidationError, p.metadata, replace(release, **change), deps, java)

    def test_version_ids_must_be_unique(self):
        for rows in (CATALOGUE[1:], CATALOGUE * 2, [dict(v, id=1) for v in CATALOGUE]):
            with patch.object(p, "request", side_effect=[GROUPS, rows]):
                self.assertRaises(p.ValidationError, p.version_ids, NAMES)

    def test_minecraft_java_release_series_only(self):
        others = [dict(name="26.1.2", id=i, gameVersionTypeID=i) for i in (50, 60, 70)]
        with patch.object(p, "request", side_effect=[GROUPS, others + CATALOGUE]):
            self.assertEqual(p.version_ids(NAMES), [1, 2, 3, 4])
        with patch.object(p, "request", side_effect=[GROUPS, others + CATALOGUE[1:]]):
            self.assertRaises(p.ValidationError, p.version_ids, NAMES)

    def test_api_credentials_stay_on_their_own_host(self):
        with patch.dict(os.environ, GH_TOKEN="github", CURSEFORGE_API_TOKEN="curseforge"), \
                patch.object(p.http.client, "HTTPSConnection") as connect:
            connection = connect.return_value
            connection.getresponse.return_value.status = 302
            self.assertRaises(p.ServiceError, p.request, p.CF_HOST, "/api/game/versions")
            connect.assert_called_once_with(p.CF_HOST, timeout=45)
            headers = connection.request.call_args.args[-1]
            self.assertEqual(headers["X-Api-Token"], "curseforge")
            self.assertNotIn("Authorization", headers)
            self.assertRaises(p.ServiceError, p.request, "api.github.com", "/test")
            self.assertNotIn("X-Api-Token", connection.request.call_args.args[-1])
            self.assertRaises(p.ValidationError, p.request, "example.org", "/test")


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.release, self.data = fixture()
        self.states, self.files = [], []
        self.answer = {"id": 4321}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "event.json"
        path.write_text(json.dumps(EVENT), encoding="utf-8")
        self.env = dict(GITHUB_EVENT_NAME="release", GITHUB_EVENT_PATH=str(path),
                        GITHUB_REPOSITORY=p.releases.REPO, GITHUB_REF="refs/tags/v1.2.3",
                        GITHUB_SHA=SHA, GITHUB_OUTPUT=str(path.with_suffix(".out")),
                        CURSEFORGE_PROJECT_ID=PROJECT, EXPECTED_SHA256=self.release.digest)
        self.enterContext(patch.object(p.releases, "api", return_value=RAW))
        self.enterContext(patch.object(p.releases, "parse", return_value=self.release))
        self.enterContext(patch.object(p, "urlopen", side_effect=lambda *a, **kw: io.BytesIO(self.data)))
        self.requests = self.enterContext(patch.object(p, "request", side_effect=self.service))
        self.enterContext(redirect_stdout(io.StringIO()))

    def service(self, host, path, body=None, content_type=None):
        if host == "api.github.com":
            if path.startswith(f"/commits/{SHA}/statuses?"):
                return self.states[::-1]
            self.assertEqual(path, f"/statuses/{SHA}")
            self.states.append(json.loads(body))
            return self.states[-1]
        self.assertEqual(host, p.CF_HOST)
        if path in ("/api/game/versions", "/api/game/version-types"):
            self.assertIsNone(body)
            return CATALOGUE if path == "/api/game/versions" else GROUPS
        self.assertEqual(path, "/api/projects/1915970/upload-file")
        self.files.append((content_type, body))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def run_mode(self, mode="publish", **options):
        with patch.dict(os.environ, {**self.env, **options}), patch("sys.argv", ["publish.py", mode]):
            p.main()

    def test_dispatch_never_uploads(self):
        for mode in ("preview", "check"):
            self.run_mode(mode, GITHUB_EVENT_NAME="workflow_dispatch")
        self.assertRaises(p.ValidationError, self.run_mode, GITHUB_EVENT_NAME="workflow_dispatch")
        self.assertEqual(self.requests.call_count, 2)
        self.requests.assert_called_with(p.CF_HOST, "/api/game/versions")

    def test_digest_handoff(self):
        self.run_mode("preview")
        self.assertIn("digest=" + self.release.digest, Path(self.env["GITHUB_OUTPUT"]).read_text())
        self.assertRaises(p.ValidationError, self.run_mode, EXPECTED_SHA256="0" * 64)
        self.requests.assert_not_called()

    def test_upload_exact_jar_once(self):
        self.run_mode()
        self.run_mode()
        self.assertEqual([r["state"] for r in self.states], ["pending", "success"])
        self.assertIn("4321", self.states[-1]["description"])
        (content_type, body), = self.files
        msg = BytesParser(policy=default).parsebytes(f"Content-Type: {content_type}\r\n\r\n".encode() + body)
        meta, jar = msg.iter_parts()
        self.assertEqual(meta.get_param("name", header="content-disposition"), "metadata")
        fields = json.loads(meta.get_payload(decode=True))
        self.assertEqual(fields["gameVersions"], [1, 2, 3, 4])
        self.assertNotIn("gameVersionNames", fields)
        self.assertEqual(fields["releaseType"], "release")
        self.assertIn("Виправлено підказку.", fields["changelog"])
        self.assertEqual([v["slug"] for v in fields["relations"]["projects"]],
                         ["ftb-library-forge", "ftb-quests-forge"])
        self.assertEqual(jar.get_filename(), "evolution2-ua-1.2.3.jar")
        self.assertEqual(jar.get_payload(decode=True), self.data)

    def test_rejected_upload_can_be_retried(self):
        self.answer = p.ServiceError(p.CF_HOST, 403)
        self.assertRaises(p.ServiceError, self.run_mode)
        self.assertEqual(self.states[-1]["state"], "failure")
        self.answer = {"id": 4321}
        self.run_mode()
        self.assertEqual(self.states[-1]["state"], "success")

    def test_unknown_outcome_blocks_duplicate(self):
        for answer in (TimeoutError(), p.ServiceError(p.CF_HOST, 503), {"id": None}):
            self.files.clear()
            self.states.clear()
            self.answer = answer
            self.assertRaises((TimeoutError, p.ServiceError, p.ValidationError), self.run_mode)
            self.assertEqual(self.states[-1]["state"], "pending")
            self.assertRaises(p.ValidationError, self.run_mode)
            self.assertEqual(len(self.files), 1)


if __name__ == "__main__":
    unittest.main()
