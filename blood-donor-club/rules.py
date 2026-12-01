"""
The club's donation rules. They follow Turk Kizilay's donor criteria:
https://www.kizilay.org.tr/SSS?id=6

This module has no database code, so every rule can be tested on its own (W10: the
rules work on Donor objects, wherever those objects come from).
"""
from dataclasses import dataclass
from datetime import date, timedelta

BLOOD_TYPES = ("O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+")
WAIT_DAYS = {"M": 90, "F": 120}  # Kizilay: men once every 90 days, women once every 120 days
MIN_AGE = 18
MAX_AGE = 65  # a donor must not have turned 65
MIN_WEIGHT_KG = 50


# W10: a dataclass writes __init__ and a readable repr for us
@dataclass
class Donor:
    id: int
    name: str
    phone: str
    blood_type: str
    sex: str  # "M" or "F"
    birth_date: date
    weight_kg: int
    last_donation: date | None = None


@dataclass
class Request:
    id: int
    hospital: str
    blood_type: str
    units: int
    received: int
    status: str  # "open" or "cancelled", as stored in the database
    created_on: date

    # W10: properties give read-only values computed from the stored fields
    @property
    def remaining(self):
        return max(self.units - self.received, 0)

    @property
    def state(self):
        if self.status == "cancelled":
            return "cancelled"
        return "complete" if self.remaining == 0 else "open"


@dataclass
class Decision:
    allowed: bool
    reason: str
    next_date: date | None = None  # first day the donor may donate again, when the wait is the only problem


def age_on(birth_date, day):
    """Full years from birth_date to day."""
    before_birthday = (day.month, day.day) < (birth_date.month, birth_date.day)
    return day.year - birth_date.year - before_birthday


def can_donate(donor, day):
    """Decides whether a donor may give whole blood on the given day."""
    age = age_on(donor.birth_date, day)
    if age < MIN_AGE:
        return Decision(False, f"{donor.name} is {age}; donors must be at least {MIN_AGE}.")
    if age >= MAX_AGE:
        return Decision(False, f"{donor.name} is {age}; donors must be younger than {MAX_AGE}.")
    if donor.weight_kg < MIN_WEIGHT_KG:
        return Decision(False, f"{donor.name} weighs {donor.weight_kg} kg; donors must weigh at least {MIN_WEIGHT_KG} kg.")

    last = donor.last_donation
    if last is not None:
        if day < last:
            return Decision(False, f"{donor.name} already has a later donation on {last}; record donations in date order.")
        wait = WAIT_DAYS[donor.sex]
        next_date = last + timedelta(days=wait)
        if day < next_date:
            who = "men" if donor.sex == "M" else "women"
            return Decision(False, f"{donor.name} donated on {last}; {who} must wait {wait} days.", next_date)

    return Decision(True, f"{donor.name} can donate.")


def antigens(blood_type):
    """The antigens on the red cells: 'AB+' -> {'A', 'B', 'D'}, 'O-' -> set(). D is the Rh antigen."""
    found = set(blood_type[:-1].replace("O", ""))
    if blood_type.endswith("+"):
        found.add("D")
    return found


def can_receive(patient_type, donor_type):
    """Red-cell rule: the donor's blood must not carry an antigen the patient does not have."""
    return antigens(donor_type) <= antigens(patient_type)


def call_list(donors, blood_type, day):
    """
    Donors who can give blood to this patient on this day, in the order to call them:
    the same blood type first, O- last (it is the only blood O- patients can receive, so we save it),
    then whoever has waited longest since their last donation.
    """
    ready = [d for d in donors if can_receive(blood_type, d.blood_type) and can_donate(d, day).allowed]
    return sorted(ready, key=lambda d: (d.blood_type != blood_type, d.blood_type == "O-", d.last_donation or date.min))


def next_available(donors, blood_type, day):
    """The compatible donor who becomes eligible soonest, as (date, donor), or None."""
    waiting = []
    for donor in donors:
        if can_receive(blood_type, donor.blood_type):
            decision = can_donate(donor, day)
            if decision.next_date is not None:
                waiting.append((decision.next_date, donor))
    return min(waiting, key=lambda pair: pair[0], default=None)
