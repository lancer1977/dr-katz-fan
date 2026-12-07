#!/usr/bin/env python3
"""Deterministic local data-integrity validator for the Dr. Katz fan archive.

Checks data/episodes.json, data/quotes.json, data/transcripts/manifest.json and
the transcript file tree. Local files only: no network access, no scraping, and
transcript content is never printed (only lengths and filenames).

This checks data integrity only. It says nothing about UI correctness or about
rights/publication decisions for any source material.

Usage: python3 scripts/validate_data.py [--root PATH]
Exit status: 0 when there are no errors (warnings allowed), 1 otherwise.
"""

import argparse
import json
import re
import sys
from pathlib import Path

EXPECTED_EPISODES = 81
FILENAME_RE = re.compile(r"^S(\d{2})E(\d{2})-[a-z0-9]+(?:-[a-z0-9]+)*\.txt$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Known, documented exceptions. Keep these narrow: keyed by exact filename and
# title so that any other duplicate still fails.
# See data/transcripts/NOTES.md ("Numbering quirk"): Forever Dreaming labels two
# topics 02x17. Both are kept as-is; one is likely mislabeled upstream.
KNOWN_DUPLICATE_SLOTS = {
    (2, 17): {
        "S02E17-henna.txt": "Henna",
        "S02E17-theory-of-intelligence.txt": "Theory of Intelligence",
    },
}


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)


def load_json(path, report):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        report.error(f"{path.name}: file not found")
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        report.error(f"{path.name}: not valid JSON ({exc})")
    return None


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def nonempty_str(value):
    return isinstance(value, str) and value.strip() != ""


def check_episodes(episodes, report):
    """Return {title: season} for valid entries."""
    titles = {}
    if not isinstance(episodes, list):
        report.error("episodes.json: top level must be an array")
        return titles
    if len(episodes) != EXPECTED_EPISODES:
        report.error(f"episodes.json: expected {EXPECTED_EPISODES} episodes, found {len(episodes)}")
    seen_ids = set()
    for i, ep in enumerate(episodes):
        where = f"episodes.json[{i}]"
        if not isinstance(ep, dict):
            report.error(f"{where}: entry must be an object")
            continue
        season, number, title = ep.get("season"), ep.get("episodeNumber"), ep.get("title")
        if not (is_int(season) and is_int(number)):
            report.error(f"{where}: season/episodeNumber must be integers")
            continue
        if not nonempty_str(title):
            report.error(f"{where}: title must be a non-empty string")
            continue
        if not (isinstance(ep.get("airDate"), str) and DATE_RE.match(ep["airDate"])):
            report.error(f"{where}: airDate must be YYYY-MM-DD")
        if not isinstance(ep.get("comedians"), list):
            report.error(f"{where}: comedians must be an array")
        key = (season, number)
        if key in seen_ids:
            report.error(f"episodes.json: duplicate episode S{season:02}E{number:02}")
        seen_ids.add(key)
        if title in titles:
            report.error(f"episodes.json: duplicate title {title!r}")
        titles[title] = season
    return titles


def check_quotes(quotes, episode_titles, report):
    if not isinstance(quotes, list):
        report.error("quotes.json: top level must be an array")
        return
    for i, q in enumerate(quotes):
        where = f"quotes.json[{i}]"
        if not isinstance(q, dict):
            report.error(f"{where}: entry must be an object")
            continue
        for field in ("quote", "speaker", "source"):
            if not nonempty_str(q.get(field)):
                report.error(f"{where}: {field} must be a non-empty string")
        if "sourceUrl" not in q:
            report.error(f"{where}: missing sourceUrl")
        ref = q.get("episode")
        if episode_titles is not None and ref is not None and ref not in episode_titles:
            report.error(f"{where}: episode {ref!r} not found in episodes.json")


def check_provenance(entry, where, report):
    """Scraped entries need sourceUrl+topicId; local ones need a source note."""
    url, topic = entry.get("sourceUrl"), entry.get("topicId")
    if url is not None or topic is not None:
        if not (nonempty_str(url) and url.startswith("https://")):
            report.error(f"{where}: sourceUrl must be an https URL for scraped entries")
        if not nonempty_str(topic):
            report.error(f"{where}: topicId must be a non-empty string for scraped entries")
        elif nonempty_str(url) and not url.endswith(f"t={topic}"):
            report.error(f"{where}: sourceUrl does not reference topicId {topic}")
    elif not nonempty_str(entry.get("source")):
        report.error(f"{where}: no provenance (needs source, or sourceUrl+topicId)")


def check_manifest(manifest, transcripts_dir, episode_titles, report):
    if not isinstance(manifest, list):
        report.error("manifest.json: top level must be an array")
        return
    if len(manifest) != EXPECTED_EPISODES:
        report.error(f"manifest.json: expected {EXPECTED_EPISODES} entries, found {len(manifest)}")
    slots, files, titles = {}, set(), set()
    for i, entry in enumerate(manifest):
        where = f"manifest.json[{i}]"
        if not isinstance(entry, dict):
            report.error(f"{where}: entry must be an object")
            continue
        season, number = entry.get("season"), entry.get("episode")
        name, title = entry.get("file"), entry.get("title")
        if not (is_int(season) and is_int(number) and nonempty_str(name) and nonempty_str(title)):
            report.error(f"{where}: needs integer season/episode and non-empty file/title")
            continue
        where = f"manifest.json[{name}]"
        match = FILENAME_RE.match(name)
        if not match:
            report.error(f"{where}: filename does not match S##E##-slug.txt")
        elif (int(match.group(1)), int(match.group(2))) != (season, number):
            report.error(f"{where}: filename disagrees with season={season} episode={number}")
        if name in files:
            report.error(f"manifest.json: duplicate file {name}")
        files.add(name)
        if title in titles:
            report.error(f"manifest.json: duplicate title {title!r}")
        titles.add(title)
        if episode_titles is None:
            pass  # cross-reference skipped; episodes.json failed to load
        elif title not in episode_titles:
            report.error(f"{where}: title {title!r} not found in episodes.json")
        elif episode_titles[title] != season:
            report.error(f"{where}: season {season} disagrees with episodes.json ({episode_titles[title]})")
        slots.setdefault((season, number), []).append((name, title))
        check_provenance(entry, where, report)
        check_transcript_file(transcripts_dir / name, entry.get("charLength"), where, report)

    for (season, number), members in sorted(slots.items()):
        if len(members) < 2:
            continue
        label = f"S{season:02}E{number:02}"
        allowed = KNOWN_DUPLICATE_SLOTS.get((season, number))
        if allowed is not None and dict(members) == allowed:
            report.warn(f"known exception: {label} shared by {sorted(allowed)} (see data/transcripts/NOTES.md)")
        else:
            report.error(f"manifest.json: duplicate episode {label}: {sorted(n for n, _ in members)}")

    missing_titles = set(episode_titles or ()) - titles
    for title in sorted(missing_titles):
        report.error(f"manifest.json: no transcript entry for episode {title!r}")

    if transcripts_dir.is_dir():
        for path in sorted(transcripts_dir.glob("*.txt")):
            if path.name not in files:
                report.error(f"transcripts/{path.name}: not listed in manifest.json")


def check_transcript_file(path, char_length, where, report):
    if not path.is_file():
        report.error(f"{where}: transcript file missing")
        return
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        report.error(f"{where}: transcript is not valid UTF-8")
        return
    if not text.strip():
        report.error(f"{where}: transcript file is empty")
    if char_length is not None:
        if not is_int(char_length):
            report.error(f"{where}: charLength must be an integer")
        elif char_length != len(text):
            report.error(f"{where}: charLength {char_length} != actual {len(text)}")


def validate(root):
    root = Path(root)
    report = Report()
    data = root / "data"
    transcripts_dir = data / "transcripts"
    episodes = load_json(data / "episodes.json", report)
    quotes = load_json(data / "quotes.json", report)
    manifest = load_json(transcripts_dir / "manifest.json", report)
    titles = None
    if episodes is None:
        report.warn("episodes.json unavailable: skipped episode cross-reference checks")
    else:
        titles = check_episodes(episodes, report)
    if quotes is not None:
        check_quotes(quotes, titles, report)
    if manifest is not None:
        check_manifest(manifest, transcripts_dir, titles, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    default_root = Path(__file__).resolve().parent.parent
    parser.add_argument("--root", default=default_root, help="repository root (default: this repo)")
    args = parser.parse_args(argv)
    report = validate(args.root)
    for msg in report.warnings:
        print(f"WARNING: {msg}")
    for msg in report.errors:
        print(f"ERROR: {msg}")
    status = "FAIL" if report.errors else "OK"
    print(f"{status}: {len(report.errors)} error(s), {len(report.warnings)} warning(s)")
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
