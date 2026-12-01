# Blood Donor Club

A command-line tool for the **coordinator of a university blood-donation club**. It keeps the club's donors, the hospitals' blood requests and every donation in a SQLite database, and answers the coordinator's daily question:

> *A hospital needs 2 units of A+. Who can donate today, and who do I call first?*

COE203 - Project 3 (Database App)

## The Problem

Student blood-donation clubs work with Türk Kızılay and local hospitals. When a hospital asks for blood, the coordinator usually scrolls through a WhatsApp group or a spreadsheet and calls people one by one. Many calls are wasted:

* the donor gave blood a few weeks ago and must still wait (men 90 days, women 120 days),
* the donor's blood type cannot be given to this patient,
* the donor is under 18, 65 or older, or weighs less than 50 kg.

And when nobody fits, the coordinator often finds out too late to ask the Kızılay blood center for help.

**Blood Donor Club** does these checks in code. For each request it prints the list of donors to call, in order, and it raises an **ALERT** with the next step when the club cannot fill the request.

## Business Rules (in the code)

All rules are in [`rules.py`](rules.py), with no database code, so each one is tested on its own.

| Rule | Where | Source |
|---|---|---|
| Age: at least 18 and younger than 65 | `can_donate()` | [Türk Kızılay FAQ](https://www.kizilay.org.tr/SSS?id=6) |
| Weight: at least 50 kg | `can_donate()` | Türk Kızılay FAQ |
| Waiting time after a donation: men 90 days, women 120 days | `can_donate()`, `WAIT_DAYS` | Türk Kızılay FAQ |
| Donations are recorded in date order (no date before the donor's last donation) | `can_donate()` | Club rule, keeps the history consistent |
| Red-cell compatibility: the donor's blood must not carry an A, B or Rh(D) antigen that the patient lacks (for example, an O- patient can only receive O-) | `can_receive()`, `antigens()` | Standard ABO/Rh compatibility chart |
| Call order: same blood type first, O- last (it is the only blood O- patients can receive, so the club saves it), then whoever has waited longest | `call_list()` | Club rule |
| A donation for a request must come from a compatible donor, on or after the request date, and the request must still be open | `cmd_donate()` in `blood_club.py` | Club rule |
| A donor who has donations cannot be deleted. The history is protected by the foreign key | `remove_donor()` + `FOREIGN KEY` | Club rule |

Not modeled: Kızılay's special cases (a lower age limit for first-time donors, and regular donors aged 65-70 with a doctor's approval) and the health questionnaire. The blood center checks these on the day.

## Database Design

**Why SQLite:** the club has one coordinator who uses one laptop. There is only one writer at a time, and the data is a few thousand rows at most. SQLite stores everything in one local file, needs no server, no account and no internet connection, and is part of Python's standard library. A server database such as PostgreSQL would only be needed if several coordinators had to edit the same data at the same time.

Three tables (`STRICT`, with foreign keys switched on by `PRAGMA foreign_keys = ON`):

```
donors (id, name, phone UNIQUE, blood_type, sex, birth_date, weight_kg)
   1
   |
   *
donations (id, donor_id -> donors.id, request_id -> requests.id or NULL, donated_on)
   *
   |
   1
requests (id, hospital, blood_type, units, status 'open'/'cancelled', created_on)
```

* One donor has many donations. One request is filled by many donations.
* A donation without a `request_id` is a walk-in donation (for example, at a campus blood drive).
* What is *derived*, not stored: a donor's last donation date (`MAX(donated_on)`), how many units a request has received (`COUNT` of its donations), and whether a request is complete. They are computed with `JOIN` queries in [`database.py`](database.py), so they can never go out of date.
* `CHECK` constraints reject an unknown blood type, sex, or a non-positive weight or unit count, even if the data comes from outside the program.

## Repository Structure

```
blood-donor-club/
├── blood_club.py           # Command-line interface (argparse): input checks, commands, messages
├── database.py             # SQLite schema and the ClubDatabase repository class (all SQL is here)
├── rules.py                # Business rules and data classes (Donor, Request, Decision), no SQL
├── tests/
│   └── test_blood_club.py  # Automated tests (unittest)
├── contributions/          # One file per team member: NAME_STUDENTID_GITHUBUSERNAME.md
├── README.md               # This file
└── .gitignore              # Keeps the generated blood_club.db and Python cache out of the repo
```

The program creates `blood_club.db` next to `blood_club.py` the first time it runs. It is not part of the repository.

## Requirements

* Python 3.11 or newer
* No external libraries. Only the standard library: `argparse`, `sqlite3`, `datetime`, `dataclasses`, `pathlib`, `sys`. The tests also use `unittest`, `tempfile`, `subprocess`.

## Usage

```
python blood_club.py --help
python blood_club.py <command> --help
```

| Command | What it does | CRUD |
|---|---|---|
| `donor add --name --phone --blood-type --sex --birth-date --weight` | Registers a donor and says if they can donate today | Create |
| `donor list [--blood-type]` | Lists donors, their last donation, and when each one can donate | Read |
| `donor show ID` | One donor, their eligibility today (with the reason) and their donation history with the hospital of each request | Read |
| `donor update ID [--name] [--phone] [--weight]` | Changes a donor's details | Update |
| `donor remove ID` | Deletes a donor, only if they have no donations | Delete |
| `donate ID [--date YYYY-MM-DD] [--request ID]` | Records a donation after checking every rule | Create |
| `request add --hospital --blood-type --units` | Saves a hospital request and prints who to call, or an ALERT | Create |
| `request list` | Lists requests with units received and their state (open / complete / cancelled) | Read |
| `request match ID` | Prints today's call list for a request, or an ALERT | Read |
| `request cancel ID` | Cancels an open request | Update |

Blood types: `O-`, `O+`, `A-`, `A+`, `B-`, `B+`, `AB-`, `AB+`. Sex: `M` or `F`. Dates: `YYYY-MM-DD`.

The program returns exit code `0` on success, `1` when a rule refuses the action or an ID does not exist, and `2` for invalid arguments.

### Example session

The output below was recorded on 2026-11-29. Dates in your output depend on the day you run it.

```
$ python blood_club.py donor add --name "Sara Ali" --phone "+90 555 111 22 33" --blood-type A+ --sex F --birth-date 2001-05-14 --weight 58
Saved donor #1: Sara Ali (A+).
Today: Sara Ali can donate.

$ python blood_club.py donor add --name "Omar Yusuf" --phone "0532 123 45 67" --blood-type O- --sex M --birth-date 1999-02-03 --weight 74
Saved donor #2: Omar Yusuf (O-).
Today: Omar Yusuf can donate.

$ python blood_club.py donor add --name "Lina Haddad" --phone "+90 544 222 33 44" --blood-type A- --sex F --birth-date 2003-09-21 --weight 48
Saved donor #3: Lina Haddad (A-).
Today: cannot donate. Lina Haddad weighs 48 kg; donors must weigh at least 50 kg.

$ python blood_club.py donate 2 --date 2026-10-15
Saved: Omar Yusuf donated on 2026-10-15.
Omar Yusuf can donate again from 2027-01-13.

$ python blood_club.py request add --hospital "City Hospital" --blood-type A+ --units 2
Saved request #1.
Request #1: City Hospital needs 2 unit(s) of A+; 0 received, 2 still needed.
Call these donors in this order:
  1. Sara Ali                 A+   +905551112233    last donated: never
ALERT: request #1 is short by 1 unit(s) of A+: 1 eligible donor(s) for 2 needed.
Next step: call the donors above, then ask the Kizilay blood center for 1 unit(s) of A+.
The next compatible donor, Omar Yusuf (05321234567), can donate from 2027-01-13.

$ python blood_club.py donate 1 --request 1
Saved: Sara Ali donated on 2026-11-29.
Sara Ali can donate again from 2027-03-29.
Request #1 still needs 1 unit(s) of A+. Next step: python blood_club.py request match 1

$ python blood_club.py donate 2 --request 1
REFUSED: Omar Yusuf donated on 2026-10-15; men must wait 90 days.
Next step: book Omar Yusuf on or after 2027-01-13.

$ python blood_club.py donor update 3 --weight 52
Updated donor #3: Lina Haddad, +905442223344, 52 kg.
Today: Lina Haddad can donate.

$ python blood_club.py donate 3 --request 1
Saved: Lina Haddad donated on 2026-11-29.
Lina Haddad can donate again from 2027-03-29.
Request #1 is complete. Next step: tell City Hospital that 2 unit(s) of A+ are ready.

$ python blood_club.py donor show 1
Donor #1: Sara Ali
  Blood type: A+   Sex: F   Age: 25   Weight: 58 kg   Phone: +905551112233
  Today: cannot donate. Sara Ali donated on 2026-11-29; women must wait 120 days. Next possible date: 2027-03-29.
  Donations (1):
    2026-11-29  request #1 (City Hospital)

$ python blood_club.py request list
  ID  Hospital                     Type Units Received  State     Created
   1  City Hospital                A+       2        2  complete  2026-11-29

$ python blood_club.py donor remove 1
Error: Sara Ali has 1 recorded donation(s). Donation history must be kept, so this donor cannot be removed.
```

Lina is A- and the patient is A+. A- blood can be given to an A+ patient, so she is on the call list after her weight was updated.

## Robustness

Every argument is checked by argparse before the database is opened. A bad value prints a usage message and exits with code `2`, never a Python traceback.

| Input | Rule | Rejected examples |
|---|---|---|
| Name / hospital | 2-60 characters: letters of any language, digits, spaces, `- ' .` | `S`, `<script>`, `Sara; rm -rf /` |
| Phone | Optional leading `+`, digits, spaces, `-`, brackets; 10-15 digits. Saved as `+` and digits only | `abc`, `123`, `+90+555` |
| Blood type | One of the 8 types, any case (`a+` becomes `A+`) | `C+`, `A`, `0-` |
| Date | Real `YYYY-MM-DD` date, not in the future, after 1900 | `29/11/2026`, `2000-02-30`, tomorrow |
| Weight | Whole number of kg, 30-250 | `-5`, `0`, `55.5`, `abc` |
| Units | Whole number, 1-20 | `0`, `-2` |
| IDs | Whole number, 1 or more | `0`, `-1`, `abc`, numbers too big for SQLite |

Other protections:

* All SQL uses `?` placeholders. User text is never put inside an SQL string, and never passed to `os.system`, `eval` or a shell.
* The user never types a file path. The data file is always `blood_club.db` next to the script, so the tool cannot be pointed at another folder.
* A damaged or unreadable data file, a full disk or a locked file prints a clear error. Changes run inside a transaction (`with conn:`), so a failed change is rolled back.
* An ID that does not exist prints which list to check (`no donor with ID 99 ...`).
* `Ctrl+C` exits with `Cancelled.`
* Output is written as UTF-8, so names like `Ayşe Yılmaz` or Arabic names do not crash the Windows console.

## Running the Tests

```
python -m unittest discover -s tests -v
```

The 22 tests run against a temporary database and never touch `blood_club.db`. They cover:

* every rule boundary (89/90 and 119/120 days, ages 17/18/64/65, 49/50 kg),
* the full 8 x 8 compatibility chart and the call order,
* rejected arguments (each one must exit with code 2 and no traceback),
* full command flows: saving and reopening data, the ALERT, completing a request, refusing an incompatible donor or a cancelled request, protecting donation history,
* a damaged data file, `Ctrl+C`, and starting the script in a fresh Python process.

## Week 11 Demo (one user action)

1. **Predict:** set up the first four commands of the example session. The club now has Sara (A+, can donate), Omar (O-, donated on 2026-10-15) and Lina (A-, 48 kg). City Hospital needs **2 units of A+**. Ask the audience: will the club be able to fill it?
2. **Run:** `python blood_club.py request add --hospital "City Hospital" --blood-type A+ --units 2`. The call list shows only Sara. Omar is compatible but must wait 90 days, so the **ALERT** says the request is short by 1 unit, gives the next step (ask the Kızılay blood center), and the date Omar becomes eligible.
3. **Change the input, change the decision:** `donor update 3 --weight 52` makes Lina eligible. `request match 1` now says there are enough donors.
4. **Reopen:** `python blood_club.py request list` and `donor show 1` show that the request and donations were saved. Follow the link: donation → request #1 → City Hospital.

## Team

| Name | Student ID |
|---|---|
| Abed Alazez Al Mohamad | 2309116389 |
| Ahmed Altaha | 2409115853 |
| Abdulsalam Badr Abdulsalam Mansour | 2409115802 |

See the `contributions/` folder for what each member did.

## Topics Demonstrated

* **W09 Databases:** SQLite file database, `CREATE TABLE ... STRICT`, `PRIMARY KEY`, `UNIQUE`, `CHECK`, `FOREIGN KEY` with `PRAGMA foreign_keys`, parameterized queries (`?`), `INSERT`, `SELECT ... WHERE / ORDER BY / GROUP BY`, `LEFT JOIN`, `COUNT` and `MAX`, `UPDATE ... WHERE`, `DELETE ... WHERE`, transactions with rollback (`with conn:`), `lastrowid`.
* **W10 Classes and objects:** `@dataclass` (`Donor`, `Request`, `Decision`), read-only `@property` (`Request.remaining`, `Request.state`), a repository class (`ClubDatabase`) that hides SQL from the rules, and rules that work on objects no matter where they come from (the tests use the same rules without a database).
* **Earlier weeks:** `argparse` sub-commands, input validation, `try/except`, f-strings, `unittest`.
