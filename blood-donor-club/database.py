"""
SQLite storage for the club: donors, hospital blood requests and donations.

W10 repository: the rest of the program asks this class for Donor and Request objects
and never writes SQL itself.
"""
import sqlite3
from datetime import date

from rules import BLOOD_TYPES, Donor, Request

_TYPE_LIST = ", ".join(f"'{t}'" for t in BLOOD_TYPES)

# W09: STRICT tables, primary keys, CHECK rules and foreign keys.
# A donation links to the donor who gave it and, optionally, to the hospital request it was for.
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS donors (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    phone      TEXT NOT NULL UNIQUE,
    blood_type TEXT NOT NULL CHECK (blood_type IN ({_TYPE_LIST})),
    sex        TEXT NOT NULL CHECK (sex IN ('M', 'F')),
    birth_date TEXT NOT NULL,
    weight_kg  INTEGER NOT NULL CHECK (weight_kg > 0)
) STRICT;

CREATE TABLE IF NOT EXISTS requests (
    id         INTEGER PRIMARY KEY,
    hospital   TEXT NOT NULL,
    blood_type TEXT NOT NULL CHECK (blood_type IN ({_TYPE_LIST})),
    units      INTEGER NOT NULL CHECK (units > 0),
    status     TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'cancelled')),
    created_on TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS donations (
    id         INTEGER PRIMARY KEY,
    donor_id   INTEGER NOT NULL REFERENCES donors(id),
    request_id INTEGER REFERENCES requests(id),
    donated_on TEXT NOT NULL
) STRICT;
"""

# W09: LEFT JOIN keeps donors who never donated; MAX finds the last donation date
DONOR_QUERY = """
SELECT d.id, d.name, d.phone, d.blood_type, d.sex, d.birth_date, d.weight_kg, MAX(n.donated_on)
FROM donors AS d
LEFT JOIN donations AS n ON n.donor_id = d.id
"""

REQUEST_QUERY = """
SELECT r.id, r.hospital, r.blood_type, r.units, COUNT(n.id), r.status, r.created_on
FROM requests AS r
LEFT JOIN donations AS n ON n.request_id = r.id
"""

# Only these columns can be changed by "donor update"; the names never come from the user
UPDATABLE_COLUMNS = ("name", "phone", "weight_kg")


def _to_donor(row):
    donor_id, name, phone, blood_type, sex, birth_date, weight_kg, last = row
    last_donation = date.fromisoformat(last) if last else None
    return Donor(donor_id, name, phone, blood_type, sex, date.fromisoformat(birth_date), weight_kg, last_donation)


def _to_request(row):
    request_id, hospital, blood_type, units, received, status, created_on = row
    return Request(request_id, hospital, blood_type, units, received, status, date.fromisoformat(created_on))


class ClubDatabase:
    def __init__(self, path):
        self.conn = sqlite3.connect(path)
        try:
            self.conn.execute("PRAGMA foreign_keys = ON")  # SQLite checks foreign keys only when asked
            self.conn.executescript(SCHEMA)
        except sqlite3.Error:
            self.conn.close()
            raise

    def close(self):
        self.conn.close()

    # ----- donors -----

    def add_donor(self, name, phone, blood_type, sex, birth_date, weight_kg):
        # W09: "with conn" commits on success and rolls back on an error
        with self.conn:
            cursor = self.conn.execute(
                "INSERT INTO donors (name, phone, blood_type, sex, birth_date, weight_kg) VALUES (?, ?, ?, ?, ?, ?)",
                (name, phone, blood_type, sex, birth_date.isoformat(), weight_kg),
            )
        return cursor.lastrowid

    def get_donor(self, donor_id):
        row = self.conn.execute(DONOR_QUERY + "WHERE d.id = ? GROUP BY d.id", (donor_id,)).fetchone()
        return _to_donor(row) if row else None

    def list_donors(self, blood_type=None):
        if blood_type:
            rows = self.conn.execute(DONOR_QUERY + "WHERE d.blood_type = ? GROUP BY d.id ORDER BY d.id", (blood_type,))
        else:
            rows = self.conn.execute(DONOR_QUERY + "GROUP BY d.id ORDER BY d.id")
        return [_to_donor(row) for row in rows]

    def donor_id_by_phone(self, phone):
        row = self.conn.execute("SELECT id FROM donors WHERE phone = ?", (phone,)).fetchone()
        return row[0] if row else None

    def update_donor(self, donor_id, changes):
        """changes maps column names from UPDATABLE_COLUMNS to their new values."""
        for column in changes:
            if column not in UPDATABLE_COLUMNS:
                raise ValueError(f"cannot update column {column!r}")
        assignments = ", ".join(f"{column} = ?" for column in changes)
        with self.conn:
            self.conn.execute(f"UPDATE donors SET {assignments} WHERE id = ?", (*changes.values(), donor_id))

    def remove_donor(self, donor_id):
        """Raises sqlite3.IntegrityError if the donor has donations: the foreign key protects the history."""
        with self.conn:
            self.conn.execute("DELETE FROM donors WHERE id = ?", (donor_id,))

    def donations_of(self, donor_id):
        """(date, request id, hospital) for each donation, oldest first; walk-in donations have no request."""
        rows = self.conn.execute(
            """SELECT n.donated_on, n.request_id, r.hospital
               FROM donations AS n
               LEFT JOIN requests AS r ON r.id = n.request_id
               WHERE n.donor_id = ?
               ORDER BY n.donated_on, n.id""",
            (donor_id,),
        )
        return [(date.fromisoformat(day), request_id, hospital) for day, request_id, hospital in rows]

    def add_donation(self, donor_id, day, request_id=None):
        with self.conn:
            cursor = self.conn.execute(
                "INSERT INTO donations (donor_id, request_id, donated_on) VALUES (?, ?, ?)",
                (donor_id, request_id, day.isoformat()),
            )
        return cursor.lastrowid

    # ----- hospital requests -----

    def add_request(self, hospital, blood_type, units, day):
        with self.conn:
            cursor = self.conn.execute(
                "INSERT INTO requests (hospital, blood_type, units, created_on) VALUES (?, ?, ?, ?)",
                (hospital, blood_type, units, day.isoformat()),
            )
        return cursor.lastrowid

    def get_request(self, request_id):
        row = self.conn.execute(REQUEST_QUERY + "WHERE r.id = ? GROUP BY r.id", (request_id,)).fetchone()
        return _to_request(row) if row else None

    def list_requests(self):
        return [_to_request(row) for row in self.conn.execute(REQUEST_QUERY + "GROUP BY r.id ORDER BY r.id")]

    def cancel_request(self, request_id):
        with self.conn:
            self.conn.execute("UPDATE requests SET status = 'cancelled' WHERE id = ?", (request_id,))
