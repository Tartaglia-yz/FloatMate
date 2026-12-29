# FloatMate

[简体中文](README.md) | [English](README.en.md)

FloatMate 是一款使用 Python、PySide6 和 SQLite 构建的轻量级桌面助手。折叠后的悬浮胶囊会置顶显示；点击胶囊即可打开面板，使用首页、专注计时、待办事项、日程安排和 AI 对话等功能。

## 使用 uv 运行

```bash
uv sync
uv run floatmate
```

## 项目结构

```text
src/floatmate/
├── __main__.py          # 应用入口
├── database.py          # SQLite 数据持久化
└── ui/
    ├── window.py        # 主窗口、导航和悬浮行为
    ├── styles.py        # Qt 共享样式
    ├── widgets.py       # 共享界面组件
    └── pages/           # 首页、待办、日程和对话页面
```

项目需要 Python 3.10 或更高版本。在 Linux 上，如果系统尚未提供 Qt 所需的平台库，请先根据所用发行版安装。SQLite 数据库会创建在操作系统为当前用户提供的应用数据目录中。

## 外部 AI 配置

从项目根目录启动时，将 `.env.example` 复制为 `.env`（如果尚不存在），并填写 OpenAI 兼容服务的 API 地址、密钥和模型名称：

```dotenv
MODEL_URL=https://api.example.com/v1
MODEL_API_KEY=your-api-key
MODEL_NAME=your-model-name
```

应用使用 OpenAI Python SDK 的 Chat Completions 接口；也可在 `MODEL_URL` 中填写完整的 `/chat/completions` 地址。外部服务地址须使用 HTTPS，本机服务可使用 HTTP。系统环境变量优先于 `.env`；每次发送时重新读取配置。`.env` 已被 Git 忽略，请勿分享或提交密钥。

发送消息时，当前对话的历史内容会一并发送至配置的服务商，请勿发送不希望共享的敏感信息。请求失败时输入会保留，不会记录为成功回复。关闭窗口时会忽略尚未完成的回复，但已发送的请求可能仍由服务商处理。

## 演示功能说明

- 折叠后的胶囊会置于其他窗口上方；展开后的面板不会置顶。两种状态下都可以拖动窗口。
- 点击短横线按钮可将面板折叠为屏幕顶部中央的小胶囊；点击胶囊可重新展开。
- 待办事项、日程和对话历史保存在本机 SQLite 数据库中。
- AI 助手按完整的多轮对话记录历史，默认保留最近 10 段未保存的对话；点击“保存”的对话不计入上限，可手动删除。
- 用户消息和 AI 回复上方显示本地日期和时间；未记录逐条时间的旧消息显示“时间未知”。
- 专注计时为本地演示功能；关闭应用后不会继续计时。
- 点击标题栏的月亮/太阳按钮可切换浅色和深色主题，选择会保存在本机。退出时，请在运行应用的终端按 `Ctrl+C`。
