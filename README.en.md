# FloatMate

[简体中文](README.md) | [English](README.en.md)

FloatMate is a lightweight desktop assistant built with Python, PySide6, and SQLite. It brings a focus timer, to-dos, agenda, and AI chat together in a simple desktop panel to help you organize your day.

## Features

- **Floating desktop capsule**: Collapse the panel to the top of the screen. The capsule stays above other windows and scrolls the next upcoming agenda entry; click the arrow to expand it.
- **Focus timer**: Start, pause, or reset a 25-minute focus session.
- **To-dos**: Add, complete, and delete tasks, and view completion progress.
- **Agenda**: The left column shows a month calendar and monthly totals for events, active days, and scheduled time. The right column displays cards for the week containing the selected date; each card shows the title, details, start time, and end time. Selecting a date changes the displayed week. Add and edit actions use dialogs, and details are optional. Events have a configurable duration (15 minutes to 24 hours, default 30 minutes) and can repeat daily, weekly, or monthly, optionally through an end date. Monthly events are skipped in months without the original day number. Editing or deleting a recurring event affects only that occurrence. Event data is kept until manually deleted. The home page and floating capsule show upcoming events in start-time order and refresh every minute.
- **Agenda reminders**: While the app is running, each event occurrence gets a topmost reminder 15 minutes before it starts and can be snoozed for five minutes. If the snoozed time would be after the event starts, no further reminder is scheduled. Dismissing or closing it ends that occurrence's reminder. Events created or rescheduled less than 15 minutes before they start are reminded immediately; reminders missed while the app was closed are not shown on restart.
- **AI assistant**: Chat with a configured OpenAI-compatible service using your conversation history.
- **Markdown replies**: AI responses render Markdown, including headings, lists, framed code blocks, and bordered tables. Adjacent blocks in the same language are grouped; different languages are kept separate. Very wide tables and code lines can be scrolled horizontally within their message bubble using a trackpad or Shift + mouse wheel, without a visible scrollbar.
- **Reply links**: HTTP and HTTPS links can be opened in the default browser; other link types are blocked.
- **Conversation history**: Keep complete multi-turn conversations. At 10 unsaved conversations, save or manually delete some before starting another. Saved conversations do not count toward the limit, and conversations are never automatically deleted.
- **New conversations**: Starting a chat from the home page or AI assistant immediately shows a new conversation and a loading indicator. The conversation is saved after a successful reply; on request failure, the input is retained. If saving fails, the reply can be copied from the warning dialog.
- **Conversation drafts**: Drafts are kept separately when switching conversations while the app is running; they are not saved after exit.
- **Reading position**: Each conversation's scroll position is retained while the app is running. Refreshes and replies preserve selections in unchanged messages; new replies only scroll automatically when already near the bottom.
- **Message timestamps**: User messages and AI replies show their local date and time. Older messages without recorded timestamps are marked as unknown.
- **Light and dark themes**: Switch themes; your choice is saved locally.
- **Local data storage**: To-dos, agenda entries, and chat history are stored in a local SQLite database. Sample to-dos and agenda entries are added only when the database is first created and are not restored after deletion.
- **To-do length**: New and edited to-dos are limited to 100 characters. Existing longer to-dos must be shortened before edits can be saved.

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

## AI configuration

When starting from the project root, copy `.env.example` to `.env` if needed and configure it:

```dotenv
MODEL_URL=https://api.example.com/v1
MODEL_API_KEY=your-api-key
MODEL_NAME=your-model-name
```

Chat uses an OpenAI-compatible Chat Completions API. `MODEL_URL` may also be the full `/chat/completions` endpoint. Remote services require HTTPS; HTTP is allowed for localhost. Environment variables override `.env` values. Configuration is read for each message. `.env` is ignored by Git; do not share or commit your key.

The current conversation history is sent to the configured provider with each request. Avoid sending information you do not want to share. On failure, the input is retained and no successful exchange is saved. Closing the window ignores an unfinished response, but the provider may still process a request already sent.

The assistant can query, create, edit, and delete to-dos and agenda entries, including changing a to-do's completion status. Every creation, edit, and deletion shows the proposed operation and **requires individual confirmation**. Edits and deletions are rejected if the record changes during confirmation. Agenda times use local time and retain the existing reminder rules.

The LangChain agent loads the bundled [organizer skill](src/floatmate/skills/organizer/SKILL.md) on demand. When it calls a read-only tool, the app reads the corresponding current data and sends the results to the configured provider. Each category is limited to 100 entries and titles to 1,000 characters; tool results identify truncation. Data included in an AI reply may also be sent as part of later conversation history. If a later model request fails after a write, the error lists completed actions; review them before retrying. Closing the window prevents subsequent tool-loop requests, but cannot retract a request already sent. The assistant does not run system commands or read other local files. It requires a model service that supports Chat Completions tool calling.

Skill instructions are stored under `src/floatmate/skills/`. Instructions guide the model; application code controls tool registration, validation, and confirmation. Adding an instruction file alone does not grant execution privileges.

The system prompt does not prescribe when a particular tool or skill should be used; the model decides whether tools are needed based on the current request and conversation context. Skill selection and tool use remain model-dependent, so prompts cannot guarantee compliance. Conversation history is still sent to the provider.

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
        └── chat.py      # AI chat
```

## Notes

The focus timer does not continue running after the app is closed.
