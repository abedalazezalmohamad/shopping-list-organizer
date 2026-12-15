# Abdulsalam Badr Abdulsalam Mansour - 2409115802

**Role:** Documentation & Testing

## My Part

### Documentation (`README.md`, `CLEANING_REPORT.md`)
*   `README.md`: the question the project answers, how to run it, what every file in the repository does, the eight raw files with their dataset names on data.ibb.gov.tr, the cleaning decisions that needed judgement, what was assumed and not cleaned, the database tables and the dashboard pages.
*   `CLEANING_REPORT.md`: the report that `pipeline.py` generates. For every step it lists the problem, what it breaks, the fix and the nuance, followed by the checks, the quarantine table and "what was not cleaned".

### Tests (`tests/test_cleaning.py`)
*   20 `unittest` tests.
*   Helpers on small synthetic data: `dam_key`, `_run_length` (per group, and missing values never join a run) and the KML `?` pattern.
*   Cleaning results on the real raw files: text dates read day-first, percentage rows turned into fractions, the spike row blanked while real zeros are kept, the conflicting duplicate date quarantined, the supply unit change, duration equal to end minus start, the outage row reconciliation, and the agreement between the two sources.
*   Database: foreign keys reject a row for an unknown dam.
*   Command line: a missing raw folder, an output path outside the project and a date that `pandas` would have guessed all give a message and exit code 2, no traceback.

### Presentation
*   Slides 7-11: cleaning steps 5 to 9 (duplicates, keys, units, and the two outage slides).

## Topics I Worked With
Markdown documentation, `unittest`, `tempfile`, `contextlib.redirect_stdout` / `redirect_stderr`, testing `argparse` exit codes.
