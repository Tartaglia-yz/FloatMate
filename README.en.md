# FloatMate

[简体中文](README.md) | [English](README.en.md)

FloatMate is a lightweight desktop assistant built with Python, PySide6, and SQLite. It brings a focus timer, to-dos, agenda, and local demo chat together in a simple desktop panel to help you organize your day.

## Features

- **Floating desktop capsule**: Collapse the panel to the top of the screen. The capsule stays above other windows and scrolls the next upcoming agenda entry; click the arrow to expand it.
- **Focus timer**: Start, pause, or reset a 25-minute focus session.
- **To-dos**: Add, complete, and delete tasks, and view completion progress.
- **Agenda**: Add and delete events, then see what's coming up on the home page and in the floating capsule.
- **Local demo assistant**: View and continue a local conversation. Replies currently use demo logic and are not connected to an external AI service.
- **Conversation history**: Save complete multi-turn conversations. The 10 most recently active unstarred conversations are kept; starred conversations are exempt and can be deleted manually.
- **Light and dark themes**: Switch themes; your choice is saved locally.
- **Local data storage**: To-dos, agenda entries, and chat history are stored in a local SQLite database. Sample data is created on first launch.

Both the collapsed capsule and expanded window can be dragged. App data is stored in the operating system's per-user application data directory.

## Requirements

- Python 3.10 or newer
- [uv](https://docs.astral.sh/uv/)
- A desktop graphical environment. On Linux, you may need to install the Qt platform libraries required by your distribution.

## Install and run

From the project root, run:

```bash
uv sync
uv run floatmate
```

Press `Ctrl+C` in the terminal running the app to exit.

## Project structure

```text
src/floatmate/
├── __main__.py          # Application entry point
├── database.py          # SQLite database and local data operations
└── ui/
    ├── window.py        # Main window, navigation, and floating capsule behavior
    ├── styles.py        # Shared Qt styles
    ├── widgets.py       # Shared UI components
    └── pages/
        ├── home.py      # Home page and focus timer
        ├── todos.py     # To-dos
        ├── schedule.py  # Agenda
        └── chat.py      # Local demo chat
```

## Notes

FloatMate is currently a local desktop demo. Chat uses built-in demo replies and does not call an external AI service. The focus timer does not continue running after the app is closed.
