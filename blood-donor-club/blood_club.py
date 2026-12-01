"""
Blood Donor Club: a command-line tool for the coordinator of a university blood-donation club.

It keeps donors, hospital blood requests and donations in a local SQLite file, decides who may
donate on a given day (Kizilay rules) and who to call first when a hospital asks for blood.
Run "python blood_club.py --help" to see every command.
"""
import argparse
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

from database import ClubDatabase
from rules import BLOOD_TYPES, WAIT_DAYS, age_on, call_list, can_donate, can_receive, next_available

# The data file always sits next to this script. The user never types a path,
# so the tool cannot be pointed at a file or folder outside its own.
DB_PATH = Path(__file__).resolve().with_name("blood_club.db")
NAME_SYMBOLS = " -'."
DIGITS = "0123456789"
MAX_ID = 10**12  # SQLite integers stop at 2**63 - 1; bigger numbers would crash the driver


# ---------------------------------------------------------------------------
# Input checks. argparse calls them; a bad value ends with a clear usage message, never a traceback.
# ---------------------------------------------------------------------------

def name_text(value):
    """A person or hospital name: 2-60 characters, letters of any language, digits, spaces and - ' ."""
    name = " ".join(value.split())
    if not 2 <= len(name) <= 60:
        raise argparse.ArgumentTypeError("must be 2 to 60 characters long")
    for char in name:
        if not (char.isalnum() or char in NAME_SYMBOLS):
            raise argparse.ArgumentTypeError(f"contains a character that is not allowed: {char!r}")
    return name


def phone_number(value):
    """Keeps an optional leading '+' and the digits: '+90 555-111 22 33' -> '+905551112233'."""
    text = value.strip()
    if any(not (char in DIGITS or char in "+ -()") for char in text) or "+" in text[1:]:
        raise argparse.ArgumentTypeError("use digits, spaces, '-', brackets and an optional leading '+'")
    digits = "".join(char for char in text if char in DIGITS)
    if not 10 <= len(digits) <= 15:
        raise argparse.ArgumentTypeError("must have 10 to 15 digits")
    return ("+" if text.startswith("+") else "") + digits


def blood_type(value):
    text = value.strip().upper()
    if text not in BLOOD_TYPES:
        raise argparse.ArgumentTypeError(f"must be one of {', '.join(BLOOD_TYPES)}")
    return text


def sex_letter(value):
    text = value.strip().upper()
    if text not in ("M", "F"):
        raise argparse.ArgumentTypeError("must be M or F")
    return text


def past_date(value):
    """A YYYY-MM-DD date from 1900 up to today."""
    try:
        day = date.fromisoformat(value.strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"use the format YYYY-MM-DD, for example {date.today()}") from None
    if day > date.today():
        raise argparse.ArgumentTypeError("cannot be in the future")
    if day.year < 1900:
        raise argparse.ArgumentTypeError("must be after 1900")
    return day


def whole_number(low, high):
    """Builds a check for a whole number between low and high."""
    def check(value):
        try:
            number = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError(f"must be a whole number, not {value[:20]!r}") from None
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return number
    return check


record_id = whole_number(1, MAX_ID)
weight = whole_number(30, 250)
units = whole_number(1, 20)


# ---------------------------------------------------------------------------
# Donor commands
# ---------------------------------------------------------------------------

def eligibility_line(donor, day):
    decision = can_donate(donor, day)
    if decision.allowed:
        return f"Today: {decision.reason}"
    line = f"Today: cannot donate. {decision.reason}"
    if decision.next_date:
        line += f" Next possible date: {decision.next_date}."
    return line


def cmd_donor_add(db, args):
    existing = db.donor_id_by_phone(args.phone)
    if existing:
        print(f"Error: donor #{existing} already has the phone number {args.phone}.", file=sys.stderr)
        return 1
    if age_on(args.birth_date, date.today()) < 16:
        print("Error: the birth date gives an age under 16. Check the date (YYYY-MM-DD).", file=sys.stderr)
        return 1
    donor_id = db.add_donor(args.name, args.phone, args.blood_type, args.sex, args.birth_date, args.weight)
    donor = db.get_donor(donor_id)
    print(f"Saved donor #{donor_id}: {donor.name} ({donor.blood_type}).")
    print(eligibility_line(donor, date.today()))
    return 0


def cmd_donor_list(db, args):
    donors = db.list_donors(args.blood_type)
    if not donors:
        print("No donors found. Add one with: python blood_club.py donor add --help")
        return 0
    today = date.today()
    print(f"{'ID':>4}  {'Name':<24} {'Type':<4} {'Phone':<16} {'Last donation':<14} Can donate")
    for donor in donors:
        decision = can_donate(donor, today)
        if decision.allowed:
            status = "today"
        elif decision.next_date:
            status = f"from {decision.next_date}"
        else:
            status = "no (age or weight)"
        last = str(donor.last_donation or "never")
        print(f"{donor.id:>4}  {donor.name:<24} {donor.blood_type:<4} {donor.phone:<16} {last:<14} {status}")
    return 0


def cmd_donor_show(db, args):
    donor = db.get_donor(args.donor_id)
    if donor is None:
        return not_found("donor", args.donor_id)
    today = date.today()
    print(f"Donor #{donor.id}: {donor.name}")
    print(f"  Blood type: {donor.blood_type}   Sex: {donor.sex}   Age: {age_on(donor.birth_date, today)}"
          f"   Weight: {donor.weight_kg} kg   Phone: {donor.phone}")
    print(f"  {eligibility_line(donor, today)}")
    donations = db.donations_of(donor.id)
    print(f"  Donations ({len(donations)}):")
    for day, request_id, hospital in donations:
        target = f"request #{request_id} ({hospital})" if request_id else "walk-in, no request"
        print(f"    {day}  {target}")
    return 0


def cmd_donor_update(db, args):
    donor = db.get_donor(args.donor_id)
    if donor is None:
        return not_found("donor", args.donor_id)
    changes = {}
    if args.name:
        changes["name"] = args.name
    if args.phone:
        owner = db.donor_id_by_phone(args.phone)
        if owner and owner != donor.id:
            print(f"Error: donor #{owner} already has the phone number {args.phone}.", file=sys.stderr)
            return 1
        changes["phone"] = args.phone
    if args.weight:
        changes["weight_kg"] = args.weight
    if not changes:
        print("Error: nothing to update. Give --name, --phone or --weight.", file=sys.stderr)
        return 1
    db.update_donor(donor.id, changes)
    donor = db.get_donor(donor.id)
    print(f"Updated donor #{donor.id}: {donor.name}, {donor.phone}, {donor.weight_kg} kg.")
    print(eligibility_line(donor, date.today()))
    return 0


def cmd_donor_remove(db, args):
    donor = db.get_donor(args.donor_id)
    if donor is None:
        return not_found("donor", args.donor_id)
    try:
        db.remove_donor(donor.id)
    except sqlite3.IntegrityError:
        count = len(db.donations_of(donor.id))
        print(f"Error: {donor.name} has {count} recorded donation(s). Donation history must be kept,"
              " so this donor cannot be removed.", file=sys.stderr)
        return 1
    print(f"Removed donor #{donor.id}: {donor.name}.")
    return 0


# ---------------------------------------------------------------------------
# Donations
# ---------------------------------------------------------------------------

def cmd_donate(db, args):
    donor = db.get_donor(args.donor_id)
    if donor is None:
        return not_found("donor", args.donor_id)
    day = args.date or date.today()

    decision = can_donate(donor, day)
    if not decision.allowed:
        print(f"REFUSED: {decision.reason}")
        if decision.next_date:
            print(f"Next step: book {donor.name} on or after {decision.next_date}.")
        return 1

    request = None
    if args.request is not None:
        request = db.get_request(args.request)
        if request is None:
            return not_found("request", args.request)
        if request.state != "open":
            print(f"REFUSED: request #{request.id} is already {request.state}.")
            return 1
        if day < request.created_on:
            print(f"REFUSED: request #{request.id} was created on {request.created_on}, after {day}.")
            return 1
        if not can_receive(request.blood_type, donor.blood_type):
            print(f"REFUSED: {donor.name} is {donor.blood_type}; a {request.blood_type} patient cannot receive it.")
            print(f"Next step: see the compatible donors with: python blood_club.py request match {request.id}")
            return 1

    db.add_donation(donor.id, day, request.id if request else None)
    print(f"Saved: {donor.name} donated on {day}.")
    print(f"{donor.name} can donate again from {day + timedelta(days=WAIT_DAYS[donor.sex])}.")
    if request:
        left = request.remaining - 1
        if left == 0:
            print(f"Request #{request.id} is complete. Next step: tell {request.hospital} that "
                  f"{request.units} unit(s) of {request.blood_type} are ready.")
        else:
            print(f"Request #{request.id} still needs {left} unit(s) of {request.blood_type}. "
                  f"Next step: python blood_club.py request match {request.id}")
    return 0


# ---------------------------------------------------------------------------
# Hospital requests
# ---------------------------------------------------------------------------

def show_match(db, request):
    """Prints who to call for a request, and an ALERT when there are not enough eligible donors."""
    print(f"Request #{request.id}: {request.hospital} needs {request.units} unit(s) of {request.blood_type}; "
          f"{request.received} received, {request.remaining} still needed.")
    if request.state != "open":
        print(f"This request is {request.state}. Nothing to do.")
        return 0

    today = date.today()
    donors = db.list_donors()
    ready = call_list(donors, request.blood_type, today)
    if ready:
        print("Call these donors in this order:")
        for number, donor in enumerate(ready, start=1):
            last = donor.last_donation or "never"
            print(f"  {number}. {donor.name:<24} {donor.blood_type:<4} {donor.phone:<16} last donated: {last}")

    if len(ready) >= request.remaining:
        print(f"Enough donors: call the first {request.remaining}.")
        return 0

    short = request.remaining - len(ready)
    print(f"ALERT: request #{request.id} is short by {short} unit(s) of {request.blood_type}: "
          f"{len(ready)} eligible donor(s) for {request.remaining} needed.")
    first = "call the donors above, then " if ready else ""
    print(f"Next step: {first}ask the Kizilay blood center for {short} unit(s) of {request.blood_type}.")
    soonest = next_available(donors, request.blood_type, today)
    if soonest:
        day, donor = soonest
        print(f"The next compatible donor, {donor.name} ({donor.phone}), can donate from {day}.")
    return 0


def cmd_request_add(db, args):
    request_id = db.add_request(args.hospital, args.blood_type, args.units, date.today())
    print(f"Saved request #{request_id}.")
    return show_match(db, db.get_request(request_id))


def cmd_request_list(db, args):
    requests = db.list_requests()
    if not requests:
        print("No requests yet. Add one with: python blood_club.py request add --help")
        return 0
    print(f"{'ID':>4}  {'Hospital':<28} {'Type':<4} {'Units':>5} {'Received':>8}  {'State':<9} Created")
    for r in requests:
        print(f"{r.id:>4}  {r.hospital:<28} {r.blood_type:<4} {r.units:>5} {r.received:>8}  {r.state:<9} {r.created_on}")
    return 0


def cmd_request_match(db, args):
    request = db.get_request(args.request_id)
    if request is None:
        return not_found("request", args.request_id)
    return show_match(db, request)


def cmd_request_cancel(db, args):
    request = db.get_request(args.request_id)
    if request is None:
        return not_found("request", args.request_id)
    if request.state != "open":
        print(f"Error: request #{request.id} is already {request.state}.", file=sys.stderr)
        return 1
    db.cancel_request(request.id)
    print(f"Cancelled request #{request.id} from {request.hospital}.")
    return 0


def not_found(kind, record):
    print(f"Error: no {kind} with ID {record}. See the IDs with: python blood_club.py {kind} list", file=sys.stderr)
    return 1


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(
        prog="blood_club.py",
        description="Blood donor club: donors, hospital requests and donations, with Kizilay eligibility rules.",
        epilog="Example: python blood_club.py request add --hospital \"City Hospital\" --blood-type A+ --units 2",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    donor = commands.add_parser("donor", help="add, list, show, update or remove donors")
    donor_commands = donor.add_subparsers(dest="action", required=True)

    add = donor_commands.add_parser("add", help="register a new donor")
    add.add_argument("--name", type=name_text, required=True)
    add.add_argument("--phone", type=phone_number, required=True)
    add.add_argument("--blood-type", type=blood_type, required=True, help=", ".join(BLOOD_TYPES))
    add.add_argument("--sex", type=sex_letter, required=True, help="M or F (decides the waiting time)")
    add.add_argument("--birth-date", type=past_date, required=True, help="YYYY-MM-DD")
    add.add_argument("--weight", type=weight, required=True, help="kilograms")
    add.set_defaults(handler=cmd_donor_add)

    listing = donor_commands.add_parser("list", help="list donors and when each one can donate")
    listing.add_argument("--blood-type", type=blood_type, help="show only this blood type")
    listing.set_defaults(handler=cmd_donor_list)

    show = donor_commands.add_parser("show", help="show one donor and their donation history")
    show.add_argument("donor_id", type=record_id)
    show.set_defaults(handler=cmd_donor_show)

    update = donor_commands.add_parser("update", help="change a donor's name, phone or weight")
    update.add_argument("donor_id", type=record_id)
    update.add_argument("--name", type=name_text)
    update.add_argument("--phone", type=phone_number)
    update.add_argument("--weight", type=weight, help="kilograms")
    update.set_defaults(handler=cmd_donor_update)

    remove = donor_commands.add_parser("remove", help="remove a donor who has no donations")
    remove.add_argument("donor_id", type=record_id)
    remove.set_defaults(handler=cmd_donor_remove)

    donate = commands.add_parser("donate", help="record a donation (checks the Kizilay rules first)")
    donate.add_argument("donor_id", type=record_id)
    donate.add_argument("--date", type=past_date, help="YYYY-MM-DD, default: today")
    donate.add_argument("--request", type=record_id, help="ID of the hospital request this donation is for")
    donate.set_defaults(handler=cmd_donate)

    request = commands.add_parser("request", help="add, list, match or cancel hospital blood requests")
    request_commands = request.add_subparsers(dest="action", required=True)

    request_add = request_commands.add_parser("add", help="save a hospital request and show who to call")
    request_add.add_argument("--hospital", type=name_text, required=True)
    request_add.add_argument("--blood-type", type=blood_type, required=True, help="the patient's blood type")
    request_add.add_argument("--units", type=units, required=True, help="number of donors needed (1-20)")
    request_add.set_defaults(handler=cmd_request_add)

    request_list = request_commands.add_parser("list", help="list all requests")
    request_list.set_defaults(handler=cmd_request_list)

    match = request_commands.add_parser("match", help="show who to call for a request today")
    match.add_argument("request_id", type=record_id)
    match.set_defaults(handler=cmd_request_match)

    cancel = request_commands.add_parser("cancel", help="cancel an open request")
    cancel.add_argument("request_id", type=record_id)
    cancel.set_defaults(handler=cmd_request_cancel)

    return parser


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
        try:
            db = ClubDatabase(DB_PATH)
        except sqlite3.Error as error:
            print(f"Error: cannot open the data file {DB_PATH.name} ({error}).", file=sys.stderr)
            return 1
        try:
            return args.handler(db, args)
        except sqlite3.Error as error:
            print(f"Error: the data file could not be read or saved ({error}). The last change was not saved.",
                  file=sys.stderr)
            return 1
        finally:
            db.close()
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    # Names can be in any language; UTF-8 output keeps the Windows console from crashing on them
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
