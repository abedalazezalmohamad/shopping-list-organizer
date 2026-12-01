# Abdulsalam Badr Abdulsalam Mansour - 2409115802

**Role:** Business Rules & Documentation

## My Part

### Business rules (`rules.py`)
*   Researched the Türk Kızılay donor criteria (https://www.kizilay.org.tr/SSS?id=6): age 18 to 64, at least 50 kg, men wait 90 days and women 120 days.
*   `can_donate()`: decides if a donor may give blood on a given day, and returns the reason and the next possible date.
*   `antigens()` and `can_receive()`: the red-cell compatibility rule (the donor must not carry an A, B or Rh antigen the patient lacks).
*   `call_list()` and `next_available()`: who to call first for a request, and which compatible donor becomes eligible soonest.
*   The data classes `Donor`, `Request` and `Decision`.

### Documentation (`README.md`)
*   The problem, the business rules table with sources, the database design, every command, an example session, robustness, and the Week 11 demo steps.

## Topics I Worked With
`@dataclass`, `@property`, `datetime` and `timedelta`, sets, `sorted()` with a key function, Markdown.
