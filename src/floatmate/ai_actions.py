from dataclasses import dataclass
from datetime import datetime

from floatmate.database import Database


@dataclass(frozen=True)
class PreparedAction:
    action: str
    category: str
    item_id: int | None
    before: dict[str, object] | None
    after: dict[str, object] | None
    description: str


def _title(value: object, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise ValueError(f"标题不能为空，且不能超过 {limit} 字。")
    return value.strip()


def _starts_at(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("日程时间必须为本地时间 YYYY-MM-DD HH:MM。")
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError as error:
        raise ValueError("日程时间必须为有效的本地时间 YYYY-MM-DD HH:MM。") from error
    if parsed.strftime("%Y-%m-%d %H:%M") != value:
        raise ValueError("日程时间必须为本地时间 YYYY-MM-DD HH:MM。")
    return value


def _current(database: Database, category: str, item_id: int) -> dict[str, object] | None:
    if category == "todo":
        sql = "SELECT id, title, done FROM todos WHERE id = ?"
    else:
        sql = (
            "SELECT id, title, details, starts_at, duration_minutes, "
            "recurrence, recurrence_until FROM events WHERE id = ?"
        )
    row = database.connection.execute(sql, (item_id,)).fetchone()
    return dict(row) if row is not None else None


def prepare_action(database: Database, action: str, args: dict[str, object]) -> PreparedAction:
    actions = {
        "create_todo": ("todo", "新增待办"),
        "update_todo": ("todo", "编辑待办"),
        "delete_todo": ("todo", "删除待办"),
        "create_event": ("event", "新增日程"),
        "update_event": ("event", "编辑日程"),
        "delete_event": ("event", "删除日程"),
    }
    if action not in actions:
        raise ValueError("不支持此操作。")
    category, label = actions[action]
    item_id = None
    before = None
    if not action.startswith("create_"):
        raw_id = args.get("id")
        if type(raw_id) is not int or raw_id <= 0:
            raise ValueError("记录 ID 必须是正整数。")
        item_id = raw_id
        before = _current(database, category, item_id)
        if before is None:
            raise ValueError("该记录不存在，请重新查询。")

    after: dict[str, object] | None = None
    if not action.startswith("delete_"):
        title = args.get("title")
        if title is None and before is not None:
            title = before["title"]
            if not isinstance(title, str):
                raise ValueError("原有标题格式无效。")
            after = {"title": title}
        else:
            after = {"title": _title(title, 100 if category == "todo" else 50)}
        if category == "todo":
            done = args.get("done")
            if done is not None and type(done) is not bool:
                raise ValueError("完成状态必须为布尔值。")
            after["done"] = done if done is not None else bool(before["done"]) if before else False
            if action == "update_todo" and args.get("title") is None and done is None:
                raise ValueError("请指定需要修改的字段。")
        else:
            starts_at = args.get("starts_at")
            if starts_at is None and before is not None:
                after["starts_at"] = before["starts_at"]
            else:
                after["starts_at"] = _starts_at(starts_at)
            if action == "update_event" and args.get("title") is None and args.get("starts_at") is None:
                raise ValueError("请指定需要修改的字段。")

    def format_item(item: dict[str, object]) -> str:
        if category == "todo":
            return f"标题：{item['title']}\n状态：{'已完成' if item['done'] else '未完成'}"
        result = f"标题：{item['title']}\n开始时间：{item['starts_at']}"
        if "details" in item:
            result += f"\n详情：{item['details'] or '无'}"
        if "duration_minutes" in item:
            result += f"\n持续时间：{item['duration_minutes']} 分钟"
        return result

    description = label
    if item_id is not None:
        description += f"（ID {item_id}）"
    if before is not None:
        description += "\n\n当前：\n" + format_item(before)
    if after is not None:
        description += "\n\n" + ("新增内容" if before is None else "修改为") + "：\n" + format_item(after)
    return PreparedAction(action, category, item_id, before, after, description)


def apply_action(database: Database, prepared: PreparedAction) -> str:
    with database.connection:
        database.connection.execute("BEGIN IMMEDIATE")
        if prepared.item_id is not None:
            if _current(database, prepared.category, prepared.item_id) != prepared.before:
                raise ValueError("记录在确认期间已改变或删除，请重新查询。")
        action, item_id, after = prepared.action, prepared.item_id, prepared.after
        if action == "create_todo" and after is not None:
            database.add_todo(str(after["title"]))
        elif action == "update_todo" and after is not None and item_id is not None:
            database.connection.execute(
                "UPDATE todos SET title = ?, done = ? WHERE id = ?",
                (after["title"], int(bool(after["done"])), item_id),
            )
        elif action == "delete_todo" and item_id is not None:
            database.delete_todo(item_id)
        elif action == "create_event" and after is not None:
            database.add_event(str(after["title"]), str(after["starts_at"]))
        elif action == "update_event" and after is not None and item_id is not None:
            database.update_event(item_id, str(after["title"]), str(after["starts_at"]))
        elif action == "delete_event" and item_id is not None:
            database.delete_event(item_id)
        else:
            raise ValueError("无效的操作。")
    return prepared.description
