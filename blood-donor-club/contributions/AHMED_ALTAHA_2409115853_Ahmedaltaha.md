# Ahmed Altaha - 2409115853

**Role:** Lead Developer

## My Part

### Command-line interface (`blood_club.py`)
*   `build_parser()`: the argparse sub-commands `donor add/list/show/update/remove`, `donate`, and `request add/list/match/cancel`.
*   Input checks used as argparse types: `name_text()`, `phone_number()`, `blood_type()`, `sex_letter()`, `past_date()` and `whole_number()`. A bad value prints a usage message and exits with code 2, never a traceback.
*   `cmd_donate()`: checks the rules before anything is saved and prints `REFUSED` with the next possible date.
*   `show_match()`: prints the call list for a request and the `ALERT` with the next step when the club cannot fill it.
*   `main()`: catches database errors and `Ctrl+C` and returns exit codes 0, 1 or 2.

### Database (`database.py`)
*   The SQLite schema: three `STRICT` tables (`donors`, `requests`, `donations`) with primary keys, `UNIQUE`, `CHECK` rules and two foreign keys, switched on with `PRAGMA foreign_keys = ON`.
*   `ClubDatabase`: the repository class that holds every SQL query, so the rest of the program never writes SQL.
*   `LEFT JOIN` queries with `MAX` and `COUNT` that compute a donor's last donation and a request's units received instead of storing them.
*   Every write runs in a transaction (`with self.conn:`), and every query uses `?` placeholders.

## Topics I Worked With
`argparse` sub-commands, custom argument types, `try/except`, f-strings, `datetime`, exit codes, `sqlite3`, SQL (`CREATE TABLE`, `INSERT`, `SELECT ... JOIN`, `UPDATE`, `DELETE`), transactions.
