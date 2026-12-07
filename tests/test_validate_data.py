"""Fixture tests for scripts/validate_data.py.

Every test builds a tiny synthetic archive in a temp dir; no real transcript
content is copied or read.
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import validate_data  # noqa: E402


def make_archive(root, n=3):
    """Write a valid n-episode synthetic archive under root."""
    data = root / "data"
    tdir = data / "transcripts"
    tdir.mkdir(parents=True)
    episodes, manifest = [], []
    for i in range(1, n + 1):
        title = f"Fixture Ep {i}"
        episodes.append({"season": 1, "episodeNumber": i, "title": title,
                         "airDate": "2000-01-01", "comedians": ["A"]})
        name = f"S01E{i:02}-fixture-ep-{i}.txt"
        text = f"synthetic line {i}\n"
        (tdir / name).write_text(text, encoding="utf-8")
        topic = str(1000 + i)
        manifest.append({"season": 1, "episode": i, "title": title, "topicId": topic,
                         "file": name, "charLength": len(text),
                         "sourceUrl": f"https://example.invalid/viewtopic.php?t={topic}"})
    quotes = [{"quote": "q", "speaker": "s", "episode": "Fixture Ep 1",
               "source": "Fixture", "sourceUrl": "https://example.invalid/q"}]
    write_json(data / "episodes.json", episodes)
    write_json(data / "quotes.json", quotes)
    write_json(tdir / "manifest.json", manifest)
    return data


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.data = make_archive(self.root)
        self.tdir = self.data / "transcripts"
        validate_data.EXPECTED_EPISODES = 3
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(setattr, validate_data, "EXPECTED_EPISODES", 81)

    def run_validator(self):
        return validate_data.validate(self.root)

    def assertErrorContains(self, report, fragment):
        self.assertTrue(any(fragment in e for e in report.errors),
                        f"no error containing {fragment!r}: {report.errors}")

    def test_valid_fixture_passes(self):
        report = self.run_validator()
        self.assertEqual(report.errors, [])
        self.assertEqual(report.warnings, [])

    def test_missing_transcript_file(self):
        (self.tdir / "S01E02-fixture-ep-2.txt").unlink()
        self.assertErrorContains(self.run_validator(), "transcript file missing")

    def test_empty_transcript_file(self):
        manifest = read_json(self.tdir / "manifest.json")
        manifest[0]["charLength"] = 0
        write_json(self.tdir / "manifest.json", manifest)
        (self.tdir / "S01E01-fixture-ep-1.txt").write_text("", encoding="utf-8")
        self.assertErrorContains(self.run_validator(), "transcript file is empty")

    def test_duplicate_episode_in_episodes_json(self):
        episodes = read_json(self.data / "episodes.json")
        episodes[2]["episodeNumber"] = 2
        write_json(self.data / "episodes.json", episodes)
        self.assertErrorContains(self.run_validator(), "duplicate episode S01E02")

    def test_duplicate_episode_in_manifest(self):
        manifest = read_json(self.tdir / "manifest.json")
        old = self.tdir / manifest[2]["file"]
        new_name = "S01E02-fixture-ep-3.txt"
        old.rename(self.tdir / new_name)
        manifest[2].update(episode=2, file=new_name)
        write_json(self.tdir / "manifest.json", manifest)
        self.assertErrorContains(self.run_validator(), "duplicate episode S01E02")

    def test_known_exception_is_only_a_warning(self):
        # Same shape as the documented 02x17 quirk; anything else still fails.
        episodes = [{"season": 2, "episodeNumber": n, "title": t, "airDate": "2000-01-01",
                     "comedians": []} for n, t in ((1, "Henna"), (2, "Theory of Intelligence"))]
        manifest = []
        for t, name in (("Henna", "S02E17-henna.txt"),
                        ("Theory of Intelligence", "S02E17-theory-of-intelligence.txt")):
            (self.tdir / name).write_text("x\n", encoding="utf-8")
            manifest.append({"season": 2, "episode": 17, "title": t, "topicId": None,
                             "file": name, "charLength": 2, "sourceUrl": None,
                             "source": "fixture"})
        for p in self.tdir.glob("S01*.txt"):
            p.unlink()
        write_json(self.data / "episodes.json", episodes)
        write_json(self.data / "quotes.json", [])
        write_json(self.tdir / "manifest.json", manifest)
        validate_data.EXPECTED_EPISODES = 2
        report = self.run_validator()
        self.assertEqual(report.errors, [])
        self.assertEqual(len(report.warnings), 1)
        self.assertIn("known exception: S02E17", report.warnings[0])

    def test_malformed_json(self):
        (self.data / "quotes.json").write_text("[{not json", encoding="utf-8")
        self.assertErrorContains(self.run_validator(), "quotes.json: not valid JSON")

    def test_manifest_lists_missing_file_and_unlisted_txt(self):
        manifest = read_json(self.tdir / "manifest.json")
        manifest.pop()
        write_json(self.tdir / "manifest.json", manifest)
        report = self.run_validator()
        self.assertErrorContains(report, "S01E03-fixture-ep-3.txt: not listed in manifest.json")
        self.assertErrorContains(report, "expected 3 entries, found 2")

    def test_filename_metadata_mismatch(self):
        manifest = read_json(self.tdir / "manifest.json")
        manifest[0]["episode"] = 9
        write_json(self.tdir / "manifest.json", manifest)
        self.assertErrorContains(self.run_validator(), "filename disagrees")

    def test_char_length_mismatch(self):
        manifest = read_json(self.tdir / "manifest.json")
        manifest[0]["charLength"] += 5
        write_json(self.tdir / "manifest.json", manifest)
        self.assertErrorContains(self.run_validator(), "charLength")

    def test_missing_provenance(self):
        manifest = read_json(self.tdir / "manifest.json")
        manifest[0].update(sourceUrl=None, topicId=None)
        write_json(self.tdir / "manifest.json", manifest)
        self.assertErrorContains(self.run_validator(), "no provenance")

    def test_quote_references_unknown_episode(self):
        write_json(self.data / "quotes.json", [{"quote": "q", "speaker": "s", "episode": "Nope",
                                                "source": "F", "sourceUrl": None}])
        self.assertErrorContains(self.run_validator(), "'Nope' not found")

    def test_cli_exit_codes(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(validate_data.main(["--root", str(self.root)]), 0)
            (self.data / "episodes.json").write_text("{", encoding="utf-8")
            self.assertEqual(validate_data.main(["--root", str(self.root)]), 1)
        self.assertIn("ERROR: episodes.json: not valid JSON", out.getvalue())
        self.assertNotIn("not found in episodes.json", out.getvalue())


if __name__ == "__main__":
    unittest.main()
