# FloatMate

FloatMate is a small desktop assistant demo built with Python, PySide6, and SQLite. The collapsed capsule stays on top; click it to open the dashboard, focus timer, to-dos, agenda, and local demo chat.

## Run with uv

```bash
uv sync
uv run floatmate
```

## Project structure

```text
src/floatmate/
├── __main__.py          # Application entry point
├── database.py          # SQLite persistence
└── ui/
    ├── window.py        # Main window, navigation, and floating behavior
    ├── styles.py        # Shared Qt stylesheet
    ├── widgets.py       # Shared widget helpers
    └── pages/           # Home, to-do, schedule, and chat page modules
```

The app requires Python 3.10 or newer. On Linux, install the desktop platform libraries required by Qt for your distribution if they are not already present. The SQLite database is created in the operating system's per-user application data directory.

## Demo scope

- The collapsed capsule stays above other windows; the expanded panel does not. Both can be dragged.
- Press the dash button to fold the panel into a small top-center capsule; click the capsule to expand it.
- To-dos, agenda entries, and chat history are stored locally in SQLite.
- The focus timer and chat interaction are local demo implementations. The chat is not connected to an external AI provider.
- Use the moon/sun button in the title bar to switch between light and dark themes; the choice is remembered locally. To exit, stop the app from the terminal with `Ctrl+C`.
