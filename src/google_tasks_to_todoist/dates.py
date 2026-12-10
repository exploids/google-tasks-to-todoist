"""Reading dates from Google Tasks and writing them in Todoist's formats."""
from datetime import datetime
from typing import NamedTuple


def parse_google_datetime(value):
    """Parses a Google Tasks RFC 3339 timestamp, returning None if it is invalid."""
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00'))
    except (AttributeError, ValueError):
        return None


def _scheduled_time(task):
    """The task's `scheduled_time` (preferring the entry marked `current`), or None."""
    entries = task.get('scheduled_time') or []
    entry = next((e for e in entries if e.get('current')), entries[0] if entries else None)
    if entry and 'start' in entry:
        return parse_google_datetime(entry['start'])
    return None


class TaskDates(NamedTuple):
    """A task's dates, as aware datetimes or None."""
    scheduled: datetime | None
    due: datetime | None


def get_task_dates(task):
    """
    Returns a task's TaskDates.

    The scheduled date comes from `scheduled_time`, where Google Takeout stores
    it; older exports only have `due`, which then serves as the scheduled date.
    When both are present, `due` is returned separately so it can be kept as a
    deadline.
    """
    scheduled = _scheduled_time(task)
    due = parse_google_datetime(task['due']) if 'due' in task else None
    if scheduled is None:
        return TaskDates(due, None)
    return TaskDates(scheduled, due)


def is_midnight(value):
    """
    Whether a local time is exactly midnight, which is how Google Tasks stores
    tasks without a time of day.
    """
    return (value.hour, value.minute, value.second) == (0, 0, 0)


def format_local_date(day, time=None):
    """Formats a date, and a time of day unless it is None, for Todoist's DATE column."""
    return day.isoformat() + (f' {time.strftime("%H:%M")}' if time is not None else '')


def format_todoist_date(value, timezone=None):
    """
    Formats an aware datetime for Todoist's DATE column in the given timezone
    (the system timezone when None); midnight becomes a date-only task.
    """
    local = value.astimezone(timezone)
    return format_local_date(local.date(), None if is_midnight(local) else local.time())


def format_todoist_day(value, timezone=None):
    """Formats an aware datetime as a date in the given timezone, e.g. for Todoist's DEADLINE column."""
    return value.astimezone(timezone).strftime('%Y-%m-%d')
