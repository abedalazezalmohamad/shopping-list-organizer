# Abed Alazez Al Mohamad - 2309116389

**Role:** Presenter, Testing & QA

## My Part

### Tests (`tests/test_blood_club.py`)
*   22 `unittest` tests that run against a temporary database, so they never touch real data.
*   Rule tests at every boundary: 89/90 and 119/120 days, ages 17/18/64/65, 49/50 kg, the full 8 x 8 blood compatibility chart, and the call order.
*   Bad-input tests: every rejected argument must exit with code 2 and print no traceback (wrong dates, negative weight, bad blood type, IDs that are too big).
*   Command tests: saving and reopening data, the ALERT, completing a request, refusing an incompatible donor, protecting donation history, a damaged data file, `Ctrl+C`, and starting the script in a fresh process.

### Week 11 presentation
*   Built the demo around one user action (a hospital request) and the four Week 11 criteria: database choice, entity organization, business logic, user interaction.

## Topics I Worked With
`unittest`, `tempfile`, `unittest.mock`, `subprocess`, `contextlib.redirect_stdout`, testing argparse errors.
