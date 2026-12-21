"""
Google Tasks recurrence rules (the `recurrences` of a task list in a Google
Takeout export) and their translation to Todoist recurring dates.

A rule looks like:

    {
        "id": "...",
        "schedule": {
            "first_instance_date": "2026-06-23T00:00:00Z",
            "interval": {"interval_multiplier": 2, "weekly": {"day_of_week": ["TUESDAY"]}},
            "end_condition": {"date_boundary": "2026-10-12T00:00:00Z"},  # optional
            "time_zone": "Asia/Jerusalem",
        },
        "stopped": true,  # optional
    }

The interval has exactly one of `daily`, `weekly`, `monthly` (with either
`day_of_month` or `monthly_day_of_week`) or `yearly`. The end condition, when
present, is an inclusive `date_boundary` or an `instance_number_limit`. Dates in
a schedule are calendar dates: only their date part is meaningful.
"""
import calendar
from collections import deque
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property
from itertools import dropwhile, islice, takewhile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

WEEKDAYS = ['MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY', 'SUNDAY']
TODOIST_WEEKDAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
ORDINALS = {1: '1st', 2: '2nd', 3: '3rd', 4: '4th', -1: 'last'}

# Bounds the search for a rule's dates, so a rule that can never produce one
# (e.g. a weekly rule without weekdays) cannot loop forever.
_MAX_STEPS = 100_000


def _last(iterable):
    """The last item of an iterable, or None if it is empty."""
    tail = deque(iterable, maxlen=1)
    return tail[0] if tail else None


def _from(first, candidates):
    """
    The candidates from `first` on, skipping periods that have no date (None).
    Candidates increase, so only those of the first period can fall before it.
    """
    return dropwhile(lambda d: d < first, filter(None, candidates))


@dataclass
class TodoistRecurrence:
    """The recurring part of a Todoist date, e.g. 'every 2 weeks'."""
    every: str
    # Whether Todoist will drift off the Google rule's days over time.
    approximate: bool = False


@dataclass
class TodoistDate:
    """A complete Todoist recurring DATE value, e.g. 'every 2 weeks starting 2026-12-15'."""
    text: str
    approximate: bool = False


def _clamped_date(year, month, day):
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _add_months(year, month, months):
    index = year * 12 + month - 1 + months
    return index // 12, index % 12 + 1


def _every(n, unit):
    return f'every {unit}' if n == 1 else f'every {n} {unit}s'


@dataclass(frozen=True)
class Daily:
    every: int

    def dates_from(self, first):
        return (first + timedelta(days=k * self.every) for k in range(_MAX_STEPS))

    def describe(self):
        return _every(self.every, 'day')

    def todoist(self):
        return TodoistRecurrence(_every(self.every, 'day'))


@dataclass(frozen=True)
class Weekly:
    every: int
    weekdays: tuple  # Sorted weekday numbers, Monday = 0.

    def dates_from(self, first):
        if not self.weekdays:
            return iter(())
        week_start = first - timedelta(days=first.weekday())
        return _from(first, (week_start + timedelta(weeks=k * self.every, days=weekday)
                             for k in range(_MAX_STEPS) for weekday in self.weekdays))

    def describe(self):
        days = ', '.join(WEEKDAYS[d].capitalize() for d in self.weekdays)
        return f'{_every(self.every, "week")} on {days}'

    def todoist(self):
        if self.every == 1 and self.weekdays:
            return TodoistRecurrence('every ' + ', '.join(TODOIST_WEEKDAYS[d] for d in self.weekdays))
        if len(self.weekdays) == 1:
            # The start date sets the weekday.
            return TodoistRecurrence(f'every {self.every} weeks')
        return None


@dataclass(frozen=True)
class MonthlyOnDay:
    every: int
    day: int

    def dates_from(self, first):
        return _from(first, (_clamped_date(*_add_months(first.year, first.month, k * self.every), self.day)
                             for k in range(_MAX_STEPS)))

    def describe(self):
        return f'{_every(self.every, "month")} on day {self.day}'

    def todoist(self):
        # The start date sets the day of the month.
        return TodoistRecurrence(_every(self.every, 'month'))


@dataclass(frozen=True)
class MonthlyOnWeekday:
    every: int
    week_number: int  # 1-based, or -1 for the last one.
    weekday: int

    def _date_in(self, year, month):
        days = [d for d in range(1, calendar.monthrange(year, month)[1] + 1)
                if calendar.weekday(year, month, d) == self.weekday]
        if self.week_number == -1:
            return date(year, month, days[-1])
        if 1 <= self.week_number <= len(days):
            return date(year, month, days[self.week_number - 1])
        return None

    def dates_from(self, first):
        return _from(first, (self._date_in(*_add_months(first.year, first.month, k * self.every))
                             for k in range(_MAX_STEPS)))

    def describe(self):
        ordinal = ORDINALS.get(self.week_number, f'#{self.week_number}')
        return f'{_every(self.every, "month")} on the {ordinal} {WEEKDAYS[self.weekday].capitalize()}'

    def todoist(self):
        ordinal = ORDINALS.get(self.week_number)
        if ordinal is None:
            return None
        if self.every == 1:
            return TodoistRecurrence(f'every {ordinal} {TODOIST_WEEKDAYS[self.weekday]}')
        # Todoist cannot repeat on the nth weekday every few months.
        return TodoistRecurrence(_every(self.every, 'month'), approximate=True)


@dataclass(frozen=True)
class Yearly:
    every: int
    month: int
    day: int

    def dates_from(self, first):
        return _from(first, (_clamped_date(first.year + k * self.every, self.month, self.day)
                             for k in range(_MAX_STEPS)))

    def describe(self):
        return f'{_every(self.every, "year")} on {calendar.month_name[self.month]} {self.day}'

    def todoist(self):
        if self.every == 1:
            return TodoistRecurrence('every year')
        return TodoistRecurrence(f'every {12 * self.every} months')


@dataclass(frozen=True)
class UnknownInterval:
    """An interval this module does not understand: it has no dates and no Todoist wording."""

    def dates_from(self, first):
        return iter(())

    def describe(self):
        return 'an unknown interval'

    def todoist(self):
        return None


def parse_interval(interval):
    """Parses the `interval` of a Google Tasks schedule."""
    n = interval.get('interval_multiplier', 1)
    try:
        if 'daily' in interval:
            return Daily(n)
        if 'weekly' in interval:
            return Weekly(n, tuple(sorted(WEEKDAYS.index(d) for d in interval['weekly']['day_of_week'])))
        if 'monthly' in interval:
            monthly = interval['monthly']
            if 'day_of_month' in monthly:
                return MonthlyOnDay(n, monthly['day_of_month'])
            by_weekday = monthly['monthly_day_of_week']
            return MonthlyOnWeekday(n, by_weekday['week_number'], WEEKDAYS.index(by_weekday['day_of_week']))
        if 'yearly' in interval:
            day_of_year = interval['yearly']['date_of_year']
            return Yearly(n, day_of_year['month'], day_of_year['day'])
    except (KeyError, ValueError):
        pass
    return UnknownInterval()


def _schedule_date(value):
    return date.fromisoformat(value[:10])


@dataclass(frozen=True)
class Rule:
    """A Google Tasks recurrence rule."""
    id: str
    first: date
    interval: object  # One of the interval types above.
    timezone_name: str | None = None
    end_date: date | None = None  # Inclusive.
    max_count: int | None = None
    stopped: bool = False

    @classmethod
    def from_google(cls, rule):
        """Parses a rule from a task list's `recurrences`, or returns None if it has no schedule."""
        schedule = rule.get('schedule', {})
        if 'id' not in rule or 'first_instance_date' not in schedule:
            return None
        end = schedule.get('end_condition', {})
        return cls(
            id=rule['id'],
            first=_schedule_date(schedule['first_instance_date']),
            interval=parse_interval(schedule.get('interval', {})),
            timezone_name=schedule.get('time_zone'),
            end_date=_schedule_date(end['date_boundary']) if 'date_boundary' in end else None,
            max_count=end.get('instance_number_limit'),
            stopped=bool(rule.get('stopped')),
        )

    def timezone(self, fallback=None):
        """The rule's timezone, or `fallback` if it has none or it is unknown."""
        try:
            return ZoneInfo(self.timezone_name)
        except (TypeError, ZoneInfoNotFoundError, ValueError):
            return fallback

    @property
    def has_end(self):
        return self.end_date is not None or self.max_count is not None

    def dates(self):
        """The rule's dates in order, honouring its end."""
        dates = self.interval.dates_from(self.first)
        if self.max_count is not None:
            dates = islice(dates, self.max_count)
        if self.end_date is not None:
            dates = takewhile(lambda d: d <= self.end_date, dates)
        return dates

    @cached_property
    def last_date(self):
        """The rule's last date, or None if it repeats forever (or has no dates)."""
        if not self.has_end:
            return None
        return _last(self.dates())

    def is_finished(self, today):
        """Whether the rule was stopped or has no dates left from `today` on."""
        return self.stopped or (self.last_date is not None and self.last_date < today)

    def date_on_or_before(self, day):
        """The latest rule date on or before `day`, or the rule's first date if there is none."""
        found = _last(takewhile(lambda d: d <= day, self.dates()))
        return found if found is not None else next(self.dates(), None)

    def date_after(self, day):
        """The first rule date after `day`, or None if the rule has ended by then."""
        return next((d for d in self.dates() if d > day), None)

    def describe(self):
        """A human-readable description, e.g. 'every week on Tuesday, starting 2026-06-23 (Asia/Jerusalem)'."""
        text = f'{self.interval.describe()}, starting {self.first.isoformat()}'
        if self.end_date is not None:
            text += f', until {self.end_date.isoformat()}'
        if self.max_count is not None:
            text += f', for {self.max_count} times'
        return f'{text} ({self.timezone_name or "unknown timezone"})'

    def todoist_date(self, start, time=None):
        """
        The Todoist DATE value repeating this rule from `start`, such as
        'every mon, thu at 08:00 starting 2026-12-14 until 2027-03-01', and
        whether it is approximate; None if Todoist cannot repeat this rule.
        """
        recurrence = self.interval.todoist()
        if recurrence is None:
            return None
        text = recurrence.every
        if time is not None:
            text += f' at {time.strftime("%H:%M")}'
        text += f' starting {start.isoformat()}'
        if self.last_date is not None:
            text += f' until {self.last_date.isoformat()}'
        return TodoistDate(text, recurrence.approximate)
