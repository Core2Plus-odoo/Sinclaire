"""A payment schedule is written once.

Cheques are handed over against a schedule on both sides of the business: a
tenant's to the company (Register PDCs) and the company's to a landlord (Issue
Landlord Cheques). Each wizard writes a whole schedule in one go, and neither
looked at what the record already held. On 24 December 2026 both were run
twice on the client's database within the hour. A tenancy of four instalments
held eight cheques, and a head lease's bills, which add up the cheques falling
on one date, would have been raised at twice the rent.

Two things are refused, and both come from the agreement's own terms.

- A cheque for an instalment that already has one. Instalments are a known
  distance apart, so a cheque dated within half that distance of a standing
  cheque is the same instalment written again. A second run of the same
  schedule lands there whether it starts on the same day or the day after. A
  date further off is another instalment, which is what lets the second year
  of a longer head lease be issued.
- More instalments than the term has. Paid in four cheques a year for one year
  is four dates, and a fifth is not on the schedule wherever it is dated.

What is left alone, on purpose:

- Amounts. Whether VAT sits inside the rent figure is still the client's to
  say (OD-33 for a commercial tenant, OD-37 for a landlord), so a total above
  the rent is not evidence of a second schedule.
- Two cheques for one date written together. That is one instalment paid in
  two parts, and the landlord's bills already add them up.
- A cheque added on its own from the record's cheque list: the one given for a
  cheque that bounced, or the second part of an instalment brought in later.
  That is one deliberate act, not a second run of the first.

Each model passes its own months-per-instalment map and its own reading of
which cheques still stand, so neither is typed again here.
"""

from dateutil.relativedelta import relativedelta

from odoo.exceptions import UserError
from odoo.tools import format_date


def due_date(cheque):
    """The day a cheque stands for: when it may be banked, else its own date."""
    return cheque.maturity_date or cheque.date


def instalments_in_term(record):
    """How many instalments the whole term has room for.

    Part of a year counts as a year: a term of 39 months paid quarterly may
    carry a cheque in its last three months.
    """
    per_year = int(record.cheque_count)
    if not (record.date_start and record.date_end) or record.date_end < record.date_start:
        return per_year
    span = relativedelta(record.date_end + relativedelta(days=1), record.date_start)
    years = span.years + (1 if span.months or span.days else 0)
    return per_year * max(years, 1)


def _same_instalment(day, other, step_months):
    """Whether two dates are no further apart than half the gap between instalments."""
    first, last = sorted((day, other))
    gap = (first + relativedelta(months=step_months)) - first
    return (last - first).days * 2 <= gap.days


def _already_covered(day, held, step_months):
    return any(_same_instalment(day, other, step_months) for other in held)


def still_to_write(record, standing, plan, schedule):
    """The lines of ``schedule`` - [(date, amount)] - no cheque stands for yet."""
    step = plan[int(record.cheque_count)]
    held = {due_date(cheque) for cheque in standing}
    room = instalments_in_term(record) - len(held)
    free = []
    for day, amount in sorted(schedule):
        if room <= 0:
            break
        if _already_covered(day, held, step):
            continue
        free.append((day, amount))
        room -= 1
    return free


def refuse_second_schedule(record, standing, plan, new_days):
    """Refuse lines that would write a schedule the record already holds."""
    env = record.env
    step = plan[int(record.cheque_count)]
    held = {due_date(cheque) for cheque in standing}
    new_days = set(new_days)
    again = sorted(day for day in new_days if _already_covered(day, held, step))
    if again:
        raise UserError(
            env._(
                "%(record)s already has a cheque for the instalment(s) these lines are for: "
                "%(days)s. Remove those lines, or close this window if the schedule is already "
                "in. To replace a cheque, or to add a second one for the same instalment, use "
                "the cheque list on the record.",
                record=record.display_name,
                days=", ".join(format_date(env, day) for day in again),
            )
        )
    total = instalments_in_term(record)
    if len(held) + len(new_days) > total:
        raise UserError(
            env._(
                "%(record)s is paid in %(per_year)s instalment(s) a year, %(total)s over its "
                "term, and has cheques for %(held)s already. These lines would add %(new)s "
                "more. Remove the lines that are not on the schedule. A cheque outside it is "
                "added one at a time, from the cheque list on the record.",
                record=record.display_name,
                per_year=int(record.cheque_count),
                total=total,
                held=len(held),
                new=len(new_days),
            )
        )
