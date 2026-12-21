# google-tasks-to-todoist

A command-line utility to convert your Google Tasks JSON exports into a CSV format compatible with Todoist, making it easier to migrate your tasks.

If you're switching from Google Tasks to Todoist, you've likely discovered that there's no direct way to import your tasks. This tool bridges that gap by converting your Google Tasks data into a structured CSV file that Todoist can import, preserving your task lists, titles, notes and dates. Links attached to a task, such as the Google Keep note it was created from, are added to its description. Google due dates are kept as Todoist deadlines (with `--use-deadlines`) or noted in the task description.

## Usage

The general usage is as follows:

1. Export your Google Tasks data as a JSON file from [Google Takeout](https://takeout.google.com/).
2. Convert the JSON file to Todoist-compatible CSV using **google-tasks-to-todoist**.
3. Import the generated CSV files into Todoist.

This project uses `uv` for project and dependency management. If you don't have `uv` installed, you can find installation instructions [here](https://docs.astral.sh/uv/getting-started/installation/).
Once you have `uv` installed, you can run the converter from your terminal using `uvx`:

```bash
uvx google-tasks-to-todoist [INPUT_FILE] [OPTIONS]
```

The script will generate a separate CSV file for each of your task lists. These files will be saved in the same directory as your input file, ready for import into Todoist.

-   `[INPUT_FILE]`: The path to your `Tasks.json` file from Google Takeout.
-   `--starred-priority PRIORITY`: Set the priority for starred tasks. The default is `2`. (1: highest priority, 4: lowest priority)
-   `--non-starred-priority PRIORITY`: Set the priority for non-starred tasks. The default is `4`. (1: highest priority, 4: lowest priority)
-   `--include-completed`: Include completed tasks in the export. By default, they are not included.
-   `--use-deadlines`: Export Google due dates as Todoist deadlines. Deadlines are only available on Todoist's Pro and Business plans; on the free plan, Todoist warns during the import and drops them. Without this option, a task's Google due date is added to its description instead.
-   `--timezone TIMEZONE`: The timezone to convert task dates to, as an IANA name such as `Europe/Berlin`. The default is your system timezone. Google stores tasks without a time at midnight, so tasks scheduled at exactly midnight become date-only tasks in Todoist.

## How to Get Your Google Tasks Data

You can export your Google Tasks data as a JSON file from [Google Takeout](https://takeout.google.com/). Select only "Tasks" to get a `Tasks.json` file.

## Example

Let's say you have a `Tasks.json` file, and you want to assign the medium priority to your starred tasks and a no priority to others.

```bash
uvx google-tasks-to-todoist Tasks.json
```

This command will:

-   **Read tasks from `Tasks.json`**.
-   **Assign medium priority (2)** to all starred tasks (the default).
-   **Assign no priority (4)** to all non-starred tasks (the default).
-   **Exclude completed tasks** (since `--include-completed` is not present).
-   **Generate CSV files** for each task list, which you can then import into Todoist.

## Recurring Tasks

Google Takeout exports every occurrence of a recurring task as a separate task, together with the rule it repeats by. The converter turns each active rule into a single recurring Todoist task (for example `every mon, thu at 08:00 starting 2026-12-14`):

-   The title, notes and time come from the latest open occurrence, and older occurrences are dropped. If no occurrence is open, the task starts at the rule's next date.
-   Past occurrences that were never completed are hidden in Google Tasks, and are not exported.
-   Completed occurrences of a rule that is still repeating are dropped, even with `--include-completed`: Todoist cannot import them as past completions of the recurring task.
-   The time of a recurring task is taken in its rule's own timezone, not `--timezone`. One-off tasks kept from ended rules use `--timezone`, like any other task.
-   Rules with an end date or a maximum number of occurrences end at the same date in Todoist.
-   Rules that were stopped or have already ended are not exported as recurring tasks. Only their latest open occurrence is exported, as a one-off task with the original rule in its description. Their completed occurrences are exported like any other completed task.

Todoist cannot repeat on a weekday of the month every few months (such as "the last Friday every 6 months"). Such tasks repeat every few months from their start date instead, drifting off the weekday over time, and are labeled `@recurrence-approximate`. Rules with no Todoist equivalent at all are exported as one-off tasks labeled `@recurrence-unknown`. In both cases the original rule is added to the task's description and a warning is printed, so you can fix them by hand.

## Development

If you prefer to clone the repository and manage dependencies locally:

1.  **Clone the repository:**
    ```bash
    git clone https://github.com/exploids/google-tasks-to-todoist.git
    cd google-tasks-to-todoist
    ```

2.  **Install dependencies:**
    ```bash
    uv sync
    ```

3.  **Run the converter:**
    ```bash
    uv run google-tasks-to-todoist [INPUT_FILE] [OPTIONS]
    ```

To run the test suite, use the following command:

```bash
uv run pytest
```

## Disclaimer

This tool is an independent project and is not affiliated with, endorsed by, or in any way officially connected with Google or Doist.
