import json
import sqlite3
import threading
from datetime import datetime
from importlib.resources import files
from pathlib import Path
from typing import Callable, Literal

from langchain_core.tools import BaseTool, tool


class ToolRequestCancelled(Exception):
    pass


def _query_entries(path: Path, category: Literal["todos", "events"]) -> str:
    if category == "todos":
        count_sql = "SELECT COUNT(*) FROM todos"
        entries_sql = (
            "SELECT id, substr(title, 1, 1000) AS title, length(title) > 1000 "
            "AS title_truncated, done FROM todos ORDER BY done, id DESC LIMIT 100"
        )
    else:
        count_sql = "SELECT COUNT(*) FROM events"
        entries_sql = (
            "SELECT id, substr(title, 1, 1000) AS title, length(title) > 1000 "
            "AS title_truncated, starts_at FROM events ORDER BY starts_at LIMIT 100"
        )

    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN")
        total = connection.execute(count_sql).fetchone()[0]
        rows = connection.execute(entries_sql).fetchall()
        queried_at = datetime.now().astimezone().isoformat(timespec="seconds")
        items = []
        for row in rows:
            item = dict(row)
            item["title_truncated"] = bool(item["title_truncated"])
            if category == "todos":
                item["done"] = bool(item["done"])
            items.append(item)
        return json.dumps({
            "queried_at": queried_at,
            "items": items,
            "total": total,
            "truncated": total > len(items),
        }, ensure_ascii=False)
    finally:
        connection.close()


def create_read_only_tools(path: Path, cancelled: threading.Event) -> list[BaseTool]:
    @tool
    def list_todos() -> str:
        """查询用户当前的待办事项和完成状态，最多返回 100 条。"""
        if cancelled.is_set():
            raise ToolRequestCancelled()
        return _query_entries(path, "todos")

    @tool
    def list_events() -> str:
        """查询用户当前的日程和开始时间，最多返回 100 条。"""
        if cancelled.is_set():
            raise ToolRequestCancelled()
        return _query_entries(path, "events")

    return [list_todos, list_events]


def create_skill_tools(
    path: Path,
    cancelled: threading.Event,
    execute_write: Callable[[str, dict[str, object]], str],
) -> list[BaseTool]:
    loaded: set[str] = set()

    @tool
    def load_skill(name: Literal["organizer"]) -> str:
        """仅在用户请求处理自己的待办或日程时读取技能说明。name 为 organizer。"""
        if cancelled.is_set():
            raise ToolRequestCancelled()
        if name != "organizer":
            return "未知技能，请使用 organizer。"
        instructions = files("floatmate.skills").joinpath(name, "SKILL.md").read_text(
            encoding="utf-8"
        )
        loaded.add(name)
        return instructions

    def write(skill: str, action: str, arguments: dict[str, object]) -> str:
        if cancelled.is_set():
            raise ToolRequestCancelled()
        if skill not in loaded:
            return json.dumps({"status": "error", "message": f"请先加载 {skill} 技能。"}, ensure_ascii=False)
        return execute_write(action, arguments)

    read_tools = {item.name: item for item in create_read_only_tools(path, cancelled)}

    def read(name: str) -> str:
        if cancelled.is_set():
            raise ToolRequestCancelled()
        if "organizer" not in loaded:
            return json.dumps({"status": "error", "message": "请先加载 organizer 技能。"}, ensure_ascii=False)
        return str(read_tools[name].invoke({}))

    @tool
    def list_todos() -> str:
        """仅在完成用户当前请求需要待办数据时查询，最多返回 100 条及其完成状态。"""
        return read("list_todos")

    @tool
    def list_events() -> str:
        """仅在完成用户当前请求需要日程数据时查询，最多返回 100 条及其开始时间。"""
        return read("list_events")

    @tool
    def create_todo(title: str) -> str:
        """新增待办，需用户确认。title 为待办标题。"""
        return write("organizer", "create_todo", {"title": title})

    @tool
    def update_todo(todo_id: int, title: str | None = None, done: bool | None = None) -> str:
        """按 ID 编辑待办标题或完成状态，需用户确认；不修改的字段留空。"""
        return write("organizer", "update_todo", {"id": todo_id, "title": title, "done": done})

    @tool
    def delete_todo(todo_id: int) -> str:
        """按 ID 删除待办，需用户确认。"""
        return write("organizer", "delete_todo", {"id": todo_id})

    @tool
    def create_event(title: str, starts_at: str) -> str:
        """新增日程，需用户确认；starts_at 使用本地时间 YYYY-MM-DD HH:MM。"""
        return write("organizer", "create_event", {"title": title, "starts_at": starts_at})

    @tool
    def update_event(
        event_id: int, title: str | None = None, starts_at: str | None = None,
    ) -> str:
        """按 ID 编辑日程，需用户确认；不修改的字段留空。时间使用 YYYY-MM-DD HH:MM。"""
        return write("organizer", "update_event", {"id": event_id, "title": title, "starts_at": starts_at})

    @tool
    def delete_event(event_id: int) -> str:
        """按 ID 删除日程，需用户确认。"""
        return write("organizer", "delete_event", {"id": event_id})

    return [
        load_skill, list_todos, list_events,
        create_todo, update_todo, delete_todo, create_event, update_event, delete_event,
    ]
