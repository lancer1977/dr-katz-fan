# Dr. Katz Fan

A fan-made archive for *Dr. Katz, Professional Therapist* (Comedy Central, 1995–2002) —
the comedians who passed through Katz's office, their quips, and (where they exist)
episode transcripts.

## Structure

- `data/episodes.json` — all 81 episodes with air dates and guest comedian(s)
- `data/quotes.json` — collected quotes, sourced from Quote Catalog / IMDb
- `data/transcript-sources.md` — the investigation into where real transcripts exist
- `data/transcripts/` — all 81 episode transcripts (78 scraped from Forever Dreaming, 3 locally transcribed from owned video), one `.txt` per episode plus `manifest.json`
- `src/` — the site itself (TBD)
- `scripts/` — scrapers used to build the data set

## Validating the data

```sh
python3 scripts/validate_data.py            # exit 0 = OK, 1 = integrity errors
python3 -m unittest discover -s tests -v    # validator fixture tests
```

The validator (Python 3 stdlib, no network) checks **local data integrity
only**: JSON parseability, unique episode identifiers, 81-episode coverage,
manifest ↔ transcript-file correspondence, non-empty transcripts,
filename/season/episode consistency, `charLength`, and that provenance fields
are present. It does not check UI correctness, and it makes no rights or
publication decisions about any source material. The documented `02x17`
duplicate (see `data/transcripts/NOTES.md`) is an explicit allowlisted
exception reported as a warning; any other duplicate fails. CI runs both
commands via `.github/workflows/validate.yml`.

## Status

Full data set collected: episode/comedian metadata, quotes, and transcripts
for all 81 episodes. Site/UI build is next.
