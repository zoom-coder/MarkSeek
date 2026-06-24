# MarkSeek v1.0.0

**DeepSeek 历史会话 → Obsidian Markdown 转换器**

将 DeepSeek 网页端导出的 JSON 历史会话文件，一键转换为格式规整的 Obsidian Markdown 笔记。

## 特性

- **零第三方依赖** — 仅需 Python 3.8+ 标准库（tkinter）
- **GUI 图形界面** — 对话列表 + 预览面板，所见即所得
- **角色筛选** — 按用户 / AI / 思考链 / 搜索分类过滤预览内容
- **逐条勾选** — 预览中可直接勾选/取消单条消息，精细控制导出内容
- **折叠导出** — 支持 `<details>` 折叠块，长对话在 Obsidian 中默认收起
- **YAML frontmatter** — 自动生成标题、创建时间等元数据
- **自动修复截断 JSON** — 即使导出文件不完整也能正常解析
- **多分支支持** — DFS 遍历所有对话分支，不遗漏任何消息

## 用法

```bash
python MarkSeek.py
```

1. 点击「加载文件」选择 DeepSeek 导出的 JSON 文件
2. 右侧选择要预览的对话
3. 使用角色筛选框和消息 ☑ 勾选控制导出内容
4. 点击「导出选择」保存为 `.md` 文件

## 输出示例

每篇笔记包含 YAML 前置元数据和折叠式的消息结构：

```markdown
---
title: 我的对话
created: 2024-01-01T12:00:00
---

<details open>
<summary>👤 User — 12:00</summary>

用户消息内容...
</details>

<details>
<summary>🤖 Assistant — 12:01</summary>

AI 回复内容...
</details>
```

## 依赖

Python 3.8+，标准库仅需 `tkinter`（Windows 自带，Linux 需 `python3-tk`）。
