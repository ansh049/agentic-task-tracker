# Task Tracker

A small Python task tracker with add, list, and complete operations, input validation, and pytest unit tests.

## Features
- Add tasks with a valid non-empty title and automatic incremental IDs.
- List all tasks showing their current status (pending/completed) and unique ID.
- Mark existing tasks as complete by ID.
- Robust input validation and JSON file persistence.

## Usage

Add a task:
```bash
python -m task_tracker.cli add "Buy groceries"
```

List tasks:
```bash
python -m task_tracker.cli list
```

Complete a task:
```bash
python -m task_tracker.cli complete 1
```

## Running Tests
```bash
pytest
```
