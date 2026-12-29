"""Run offline with python -m unittest discover -s site."""
import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import build
import releases

DIGEST = "ab" * 32


def fixture(number=8):
    version, pack = f"9.0.{number}", f"4.0.{number}"
    filename = f"evolution2-ua-{version}.jar"
    name = f"Evolution 2 UA {version} для FTB Evolution 2 {pack}"
    return {
        "id": number, "tag_name": "v" + version, "name": name,
        "body": (f"**{name}** · Minecraft Java Edition **8.0.0** · NeoForge **8.0.0.1**\n\n"
                 f"## Що змінилося\n\n- Перша зміна.\n- Другий рядок.\n\n**SHA-256** {DIGEST}"),
        "draft": False, "prerelease": False, "published_at": f"2025-06-0{number}T09:30:00Z",
        "assets": [{
            "name": filename, "size": 5000000, "state": "uploaded", "digest": "sha256:" + DIGEST,
            "browser_download_url": f"{releases.GITHUB}/releases/download/v{version}/{filename}",
        }],
    }


class Selection(unittest.TestCase):
    def test_latest_even_if_published_earlier(self):
        current, previous = releases.select([fixture(), fixture(9)], "v9.0.8")
        self.assertEqual(current.pack, "4.0.8")
        self.assertEqual(previous[0].version, "9.0.9")

    def test_skip_drafts_and_prereleases(self):
        for flag in ("draft", "prerelease"):
            raw = fixture(9)
            raw[flag] = True
            current, history = releases.select([raw, fixture()], raw["tag_name"])
            self.assertEqual(current.version, "9.0.8")
            self.assertFalse(history)

    def test_unsupported_assets_and_missing_upload_fall_back_as_one_unit(self):
        for mode in ("empty", "source", "wrong_name", "pending", "zero", "extra", "bad_url", "bad_hash"):
            with self.subTest(mode):
                new = fixture(9)
                jar = new["assets"][0]
                if mode == "empty":
                    new["assets"] = []
                elif mode == "source":
                    jar["name"] = "Source code.zip"
                elif mode == "wrong_name":
                    jar["name"] = "evolution2-ua-9.0.0.jar"
                elif mode == "pending":
                    jar["state"] = "starter"
                elif mode == "zero":
                    jar["size"] = 0
                elif mode == "extra":
                    new["assets"].append(dict(jar))
                elif mode == "bad_url":
                    jar["browser_download_url"] = "https://example.org/mod.jar"
                else:
                    jar["digest"] = "sha256:" + "0" * 64
                current, old = releases.select([fixture(), new], new["tag_name"])
                page = build.render(current, old)
                self.assertEqual(current, releases.parse(fixture()))
                self.assertNotIn("9.0.9", page)
                self.assertNotIn("4.0.9", page)

    def test_declared_compatibility(self):
        for original, other in (("4.0.8", "4.0.7"), ("9.0.8", "9.0.6"),
                                ("4.0.8", "4.0.8 або 4.0.6"), ("4.0.8", "4.0.8 / 4.0.9"),
                                ("4.0.8", ""), ("8.0.0.1", "8.1.0.1"), ("4.0.8", "4.0.8-beta")):
            with self.subTest(other):
                raw = fixture()
                raw["body"] = raw["body"].replace(original, other)
                with self.assertRaises(ValueError):
                    releases.parse(raw)

    def test_legacy_declaration_and_migration_instructions(self):
        raw = fixture()
        raw["body"] = ("Перший випуск.\r\n\r\n## Сумісність\r\n\r\n"
                       "FTB Evolution 2 4.0.8 · Minecraft Java Edition 8.0.0 · NeoForge 8.0.0.1\r\n\r\n"
                       "Для FTB Evolution 2 4.0.5 є інший файл.\r\n\r\nSHA-256 " + DIGEST)
        self.assertEqual(releases.parse(raw).pack, "4.0.8")

    def test_warning_in_history_only(self):
        flagged = fixture(9)
        flagged["body"] = "> [!WARNING]\n> Збій запуску.\n\n" + flagged["body"]
        current, older = releases.select([fixture(), flagged], flagged["tag_name"])
        html = build.render(current, older)
        self.assertIn("Збій запуску.", html)
        self.assertIn("/releases/tag/v9.0.9", html)
        self.assertNotIn("/releases/download/v9.0.9", html)

    def test_fail_closed_when_everything_is_missing(self):
        with self.assertRaises(ValueError):
            releases.select([], "v9.0.8")

    def test_pagination(self):
        with patch("releases.api", side_effect=[fixture(), [fixture()] * 100, [fixture(7)]]) as api:
            result, latest = releases.fetch()
        self.assertEqual((len(result), latest), (101, "v9.0.8"))
        self.assertEqual(api.call_count, 3)

    def test_bad_download_rejected(self):
        from io import BytesIO
        with patch("build.urlopen", return_value=BytesIO(b"HTML")):
            with self.assertRaises(ValueError):
                build.verify_download(releases.parse(fixture()))


class HTML(unittest.TestCase):
    def test_windows_and_linux_outputs_match(self):
        with TemporaryDirectory() as temp:
            source = Path(temp) / "source.css"
            source.write_bytes(b"a {}\r\n")
            build.copy_static(source, Path(temp) / "out.css")
            self.assertEqual((Path(temp) / "out.css").read_bytes(), b"a {}\n")

    def test_static_links_schema_and_screen_assets(self):
        current = releases.parse(fixture())
        html = build.render(current, [], "test_verification-key")
        HTMLParser().feed(html)
        self.assertEqual(html.count("<h1 "), 1)
        self.assertIn('lang="uk"', html)
        self.assertIn('name="google-site-verification" content="test_verification-key"', html)
        self.assertIn('rel="canonical" href="' + releases.URL + '"', html)
        self.assertIn('href="' + current.jar + '" download', html)
        self.assertEqual(html.count('href="' + build.REPORT + '"'), 2)
        data = json.loads(re.search('application/ld\\+json">(.*?)</script>', html, re.S)[1])
        self.assertEqual(data["downloadUrl"], current.jar)
        self.assertEqual(data["softwareVersion"], current.version)
        self.assertIn(f"Українізатор FTB Evolution 2 {current.pack}", data["description"])
        self.assertIn(f"Evolution 2 UA {current.version}", data["description"])
        self.assertIn(f'<meta name="description" content="{data["description"]}">', html)
        self.assertIn('name="robots" content="index,follow,max-image-preview:large"', html)

    def test_host_identity(self):
        current = releases.parse(fixture())
        html = build.render(current, [])
        self.assertEqual(build.HOME, "https://chmuk1ch.github.io/")
        for name in ("favicon.ico", "sunflower-96.png", "sunflower-192.png"):
            self.assertIn(f'rel="icon" href="{build.HOME}{name}"', html)
        self.assertIn(f'href="{build.HOME}">Про проєкт</a>', html)
        schema = json.loads(re.search(r'application/ld\+json">(.*?)</script>', html, re.S)[1])
        self.assertEqual(schema["@id"], releases.URL + "#app")
        self.assertEqual(schema["mainEntityOfPage"]["isPartOf"]["@id"], build.HOME + "#website")

    def test_compatibility_at_download_and_date_in_news(self):
        current = releases.parse(fixture())
        html = build.render(current, [releases.parse(fixture(7))])
        facts = html.split('<dl class="facts">', 1)[1].split("</dl>", 1)[0]
        self.assertIn(f"FTB Evolution 2 <strong>{current.pack}</strong>", facts)
        self.assertIn(f"Java Edition {current.minecraft}", facts)
        self.assertIn(f"<dt>NeoForge</dt><dd>{current.loader}</dd>", facts)
        self.assertIn(f"Evolution 2 UA {current.version}", facts)
        versions = html.split('<details class="versions">', 1)[1].split("</details>", 1)[0]
        self.assertIn(f'href="{build.GUIDE}#оновлення-й-видалення"', versions)
        news = html.split('<div class="byline">', 1)[1].split("</div>", 1)[0]
        self.assertIn(f'href="{current.page}"', news)
        self.assertIn(f'<time datetime="{current.date}">{current.published:%d.%m.%Y}</time>', news)
        self.assertNotIn('id="questions"', html)

    def test_gallery_links_and_cache_keys(self):
        html = build.render(releases.parse(fixture()), [])
        for slug, *_ in build.SCREENS:
            prefix = f"assets/screens/{slug}"
            with self.subTest(slug=slug):
                self.assertTrue((build.ROOT / f"{prefix}.webp").is_file())
                self.assertIn(f'href="{prefix}.webp"', html)
                self.assertIn('data-detail="' + build.asset(prefix + '-detail.webp') + '"', html)
                self.assertIn('src="' + build.asset(prefix + '-sm.webp') + '"', html)
        for path in ("gallery.js", "site.css"):
            self.assertIn(build.asset(path), html)

    def test_notes_are_plain_text(self):
        raw = fixture()
        raw["body"] = raw["body"].replace("Перша зміна.", "<script>alert(1)</script>")
        html = build.render(releases.parse(raw), [])
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("google-site-verification", html)

    def test_verification_value_only(self):
        with self.assertRaises(ValueError):
            build.render(releases.parse(fixture()), [], '"><script>')


if __name__ == "__main__":
    unittest.main()
