#!/usr/bin/env python3
"""
MarkSeek v1.0.0 — DeepSeek 历史会话导出 → Obsidian Markdown 转换工具

功能：
  1. 加载 DeepSeek 导出的 JSON 历史会话文件（支持自动修复截断）
  2. 预览所有对话列表
  3. 选择指定对话或全部转换
  4. 输出为 Obsidian 兼容的 Markdown 文件（含 YAML frontmatter）

依赖：Python 3.8+ 标准库（tkinter, json, pathlib, threading, dataclasses）
"""

__version__ = '1.0.0'

import json
import re
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional

try:
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
except ImportError:
    print("错误：需要 tkinter，请安装 python3-tk")
    sys.exit(1)

# ── 统一界面风格 ──
STYLE = {
    "root_bg":   "#f0f8ff",
    "frame_bg":  "#e6f2ff",
    "btn_bg":    "#4a7abc",
    "btn_fg":    "white",
    "btn_go":    "#27ae60",
    "btn_danger":"#e74c3c",
    "font":      ("Microsoft YaHei", 11),
    "font_bold": ("Microsoft YaHei", 13, "bold"),
    "font_big":  ("Microsoft YaHei", 16, "bold"),
    "title_fg":  "#2c3e50",
    "status_bg": "#d0e0f0",
}

# ═══════════════════════ Model ═══════════════════════

@dataclass
class Message:
    role: str
    content: str
    model: str
    timestamp: str


@dataclass
class Conversation:
    conv_id: str
    title: str
    created_at: str
    updated_at: str
    messages: List[Message] = field(default_factory=list)


def parse_deepseek_json(file_path: str) -> List[Conversation]:
    raw = Path(file_path).read_text(encoding='utf-8')
    data = _safe_json_load(raw)
    if data is None:
        raise ValueError("无法解析 JSON 文件，文件可能已严重损坏")

    conversations = []
    for item in data:
        conv = _parse_conversation_item(item)
        if conv:
            conversations.append(conv)
    return conversations


def _safe_json_load(text: str) -> Optional[List]:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    cleaned = text.strip().rstrip(',').rstrip()
    if not cleaned.endswith(']'):
        cleaned += ']'
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    try:
        dec = json.JSONDecoder()
        data, pos = dec.raw_decode(text)
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return [data]
    except json.JSONDecodeError:
        pass

    try:
        objs = []
        idx = text.find('{')
        while idx >= 0:
            try:
                dec = json.JSONDecoder()
                obj, end = dec.raw_decode(text, idx)
                if isinstance(obj, dict) and obj.get('id') and obj.get('mapping'):
                    objs.append(obj)
                idx = end
            except json.JSONDecodeError:
                idx = text.find('{', idx + 1)
        if objs:
            return objs
    except Exception:
        pass

    return None


def _parse_conversation_item(item: dict) -> Optional[Conversation]:
    conv_id = item.get('id', '')
    title = item.get('title', '').strip() or '无标题'
    created = item.get('inserted_at', '')
    updated = item.get('updated_at', '')
    mapping = item.get('mapping', {})
    messages = _walk_mapping(mapping)
    if not messages:
        return None
    return Conversation(
        conv_id=conv_id, title=title,
        created_at=created, updated_at=updated,
        messages=messages,
    )


def _walk_mapping(mapping: dict) -> List[Message]:
    root = mapping.get('root')
    if not root:
        return []

    messages = []

    def _process_node(node_id: str):
        node = mapping.get(node_id)
        if not node:
            return
        msg_data = node.get('message')
        if msg_data and msg_data.get('fragments'):
            model = msg_data.get('model', '')
            ts = msg_data.get('inserted_at', '')
            for frag in msg_data['fragments']:
                ftype = frag.get('type', '')
                if ftype == 'REQUEST':
                    content = frag.get('content', '')
                    if content:
                        messages.append(Message('user', content, model, ts))
                elif ftype == 'RESPONSE':
                    content = frag.get('content', '')
                    if content:
                        messages.append(Message('assistant', content, model, ts))
                elif ftype == 'THINK':
                    content = frag.get('content', '')
                    if content:
                        messages.append(Message('think', content, model, ts))
                elif ftype == 'SEARCH':
                    content = _fmt_search_results(frag.get('results', []))
                    if content:
                        messages.append(Message('search', content, model, ts))
        for child_id in node.get('children', []):
            _process_node(child_id)

    for child_id in root.get('children', []):
        _process_node(child_id)

    return messages


def _fmt_search_results(results: List[dict]) -> str:
    parts = []
    for i, r in enumerate(results):
        if r.get('is_hidden') == 'True':
            continue
        title = r.get('title', '')
        url = r.get('url', '')
        snippet = r.get('snippet', '')
        site = r.get('site_name', '')
        idx = r.get('cite_index', str(i + 1))
        parts.append(f'{idx}. **[{title}]({url})**')
        if site:
            parts[-1] += f' — *{site}*'
        if snippet:
            parts.append(f'   > {snippet}')
    return '\n\n'.join(parts) if parts else ''


def conversation_to_markdown(conv: Conversation) -> str:
    lines = []
    lines.append('---')
    lines.append(f'title: "{_escape_yaml(conv.title)}"')
    lines.append('source: deepseek')
    lines.append(f'conversation_id: "{conv.conv_id}"')
    lines.append(f'created: "{conv.created_at}"')
    lines.append(f'updated: "{conv.updated_at}"')
    if conv.messages:
        lines.append(f'model: "{conv.messages[0].model}"')
    lines.append('---')
    lines.append('')
    lines.append(f'# {conv.title}')
    lines.append('')

    if conv.created_at and conv.updated_at:
        c = _format_timestamp(conv.created_at)
        u = _format_timestamp(conv.updated_at)
        lines.append(f'> {c} — {u}')
        lines.append('')

    for i, msg in enumerate(conv.messages):
        if i > 0:
            lines.append('')
            lines.append('---')
            lines.append('')

        if msg.role == 'user':
            role_icon, role_label, expanded = '👤', 'User', True
        elif msg.role == 'assistant':
            role_icon, role_label, expanded = '🤖', 'Assistant', True
        elif msg.role == 'think':
            role_icon, role_label, expanded = '💭', 'Thinking', False
        elif msg.role == 'search':
            role_icon, role_label, expanded = '🔍', 'Search', False
        else:
            role_icon, role_label, expanded = '❓', msg.role, True

        ts = _format_timestamp(msg.timestamp)
        open_attr = ' open' if expanded else ''
        lines.append(f'<details{open_attr}>')
        lines.append(f'<summary>{role_icon} {role_label} — {ts}</summary>')
        lines.append('')
        lines.append(msg.content)
        lines.append('')
        lines.append('</details>')

    lines.append('')
    return '\n'.join(lines)


def _escape_yaml(text: str) -> str:
    return text.replace('"', '\\"').replace('\n', ' ')


def _format_timestamp(ts: str) -> str:
    if not ts:
        return ''
    try:
        return f'{ts[:10]} {ts[11:19]}'
    except Exception:
        return ts


def safe_filename(conv: Conversation) -> str:
    date_str = (conv.created_at[:10]
                if conv.created_at and len(conv.created_at) >= 10
                else 'unknown')
    title = conv.title
    clean = re.sub(r'[<>:"/\\|?*]', '_', title)
    clean = clean.strip().replace(' ', '_')
    clean = re.sub(r'_+', '_', clean)[:80]
    if not clean:
        clean = '无标题'
    return f'{date_str}_{clean}.md'


# ═══════════════════════ View ═══════════════════════

class MarkSeekApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title('MarkSeek v1.0.0 — DeepSeek → Obsidian 会话转换器')
        self.root.geometry('920x620')
        self.root.minsize(700, 500)
        self.root.configure(bg=STYLE['root_bg'])
        self.root.protocol('WM_DELETE_WINDOW', self._on_close)

        self.conversations: List[Conversation] = []
        self._selected_conv: Optional[Conversation] = None
        self._msg_checks: List[bool] = []
        self._visible_indices: List[int] = []
        self._role_filters = {'user': True, 'assistant': True, 'think': True, 'search': True}
        self._filter_vars: dict = {}
        self.input_file = tk.StringVar()
        self.output_dir = tk.StringVar()
        self.status_text = tk.StringVar(value='就绪')
        self._processing = False

        self._setup_menu()
        self._setup_ui()

    # ── 菜单 ──
    def _setup_menu(self):
        menubar = tk.Menu(self.root, font=STYLE['font'])
        self.root.config(menu=menubar)

        fm = tk.Menu(menubar, tearoff=False, font=STYLE['font'])
        fm.add_command(label='打开 JSON 文件', command=self._on_load_file, accelerator='Ctrl+O')
        fm.add_separator()
        fm.add_command(label='退出', command=self._on_close, accelerator='Ctrl+Q')
        menubar.add_cascade(label='文件', menu=fm)

        hm = tk.Menu(menubar, tearoff=False, font=STYLE['font'])
        hm.add_command(label='关于 MarkSeek', command=self._show_about)
        menubar.add_cascade(label='帮助', menu=hm)

        self.root.bind('<Control-o>', lambda e: self._on_load_file())
        self.root.bind('<Control-O>', lambda e: self._on_load_file())
        self.root.bind('<Control-q>', lambda e: self._on_close())
        self.root.bind('<Control-Q>', lambda e: self._on_close())

    # ── 界面 ──
    def _setup_ui(self):
        header = tk.Frame(self.root, bg=STYLE['root_bg'])
        header.pack(fill=tk.X, pady=(12, 4))
        tk.Label(header, text='MarkSeek', font=STYLE['font_big'],
                 bg=STYLE['root_bg'], fg=STYLE['title_fg']).pack(side=tk.LEFT, padx=16)
        tk.Label(header, text='DeepSeek → Obsidian 会话转换器', font=STYLE['font_bold'],
                 bg=STYLE['root_bg'], fg=STYLE['title_fg']).pack(side=tk.LEFT, padx=(4, 0))

        # 文件选择
        ff = tk.Frame(self.root, bg=STYLE['root_bg'])
        ff.pack(fill=tk.X, padx=16, pady=4)

        tk.Label(ff, text='输入文件:', font=STYLE['font'],
                 bg=STYLE['root_bg'], fg=STYLE['title_fg']).grid(row=0, column=0, sticky='w')
        self.entry_in = tk.Entry(ff, textvariable=self.input_file, font=STYLE['font'],
                                 relief=tk.SUNKEN, state='readonly',
                                 readonlybackground='white')
        self.entry_in.grid(row=0, column=1, sticky='ew', padx=4)
        tk.Button(ff, text='浏览', command=self._on_load_file,
                  bg=STYLE['btn_bg'], fg=STYLE['btn_fg'],
                  font=STYLE['font'], width=8).grid(row=0, column=2)

        tk.Label(ff, text='输出目录:', font=STYLE['font'],
                 bg=STYLE['root_bg'], fg=STYLE['title_fg']).grid(row=1, column=0, sticky='w', pady=(4, 0))
        self.entry_out = tk.Entry(ff, textvariable=self.output_dir, font=STYLE['font'],
                                  relief=tk.SUNKEN, state='readonly',
                                  readonlybackground='white')
        self.entry_out.grid(row=1, column=1, sticky='ew', padx=4, pady=(4, 0))
        tk.Button(ff, text='浏览', command=self._on_select_output,
                  bg=STYLE['btn_bg'], fg=STYLE['btn_fg'],
                  font=STYLE['font'], width=8).grid(row=1, column=2, pady=(4, 0))

        ff.columnconfigure(1, weight=1)

        # ── 主区域：左全文 + 右双列表 ──
        main_pw = tk.PanedWindow(self.root, orient=tk.HORIZONTAL,
                                  bg=STYLE['root_bg'], sashwidth=4, sashrelief=tk.RAISED)
        main_pw.pack(fill=tk.BOTH, expand=True, padx=16, pady=4)

        # ── 左侧 60%：全文预览 ──
        left_frame = tk.Frame(main_pw, bg=STYLE['root_bg'])

        # 顶部工具栏
        tb = tk.Frame(left_frame, bg=STYLE['root_bg'])
        tb.pack(fill=tk.X, pady=(0, 4))
        tk.Label(tb, text='全文预览', font=STYLE['font_bold'],
                 bg=STYLE['root_bg'], fg=STYLE['title_fg']).pack(side=tk.LEFT, padx=2)
        tk.Label(tb, text='筛选:', font=STYLE['font'],
                 bg=STYLE['root_bg'], fg=STYLE['title_fg']).pack(side=tk.LEFT, padx=(10, 2))

        for role, label in [('user', '用户'), ('assistant', 'AI'),
                             ('think', '思考链'), ('search', '搜索')]:
            var = tk.BooleanVar(value=True)
            self._filter_vars[role] = var
            cb = tk.Checkbutton(tb, text=label, variable=var,
                                 font=STYLE['font'], bg=STYLE['root_bg'],
                                 command=self._on_filter_change)
            cb.pack(side=tk.LEFT, padx=(4, 0))

        self.btn_filter_all = tk.Button(tb, text='全部显示',
                                         font=STYLE['font'], bg=STYLE['btn_bg'], fg=STYLE['btn_fg'],
                                         command=self._on_filter_all, relief=tk.FLAT, padx=8, pady=0)
        self.btn_filter_all.pack(side=tk.LEFT, padx=(8, 0))

        self.btn_export = tk.Button(tb, text='导出选择',
                                     command=self._on_export_selected,
                                     bg=STYLE['btn_go'], fg=STYLE['btn_fg'],
                                     font=STYLE['font'], width=10, state='disabled')
        self.btn_export.pack(side=tk.RIGHT, padx=(0, 2))

        # 全文预览 Text
        preview_outer = tk.Frame(left_frame, bg=STYLE['frame_bg'], relief=tk.SUNKEN, bd=1)
        preview_outer.pack(fill=tk.BOTH, expand=True, pady=(0, 4))
        self.preview_text = tk.Text(preview_outer, wrap=tk.WORD,
                                     font=('Microsoft YaHei', 11),
                                     bg='white', fg='#1a1a1a', state='disabled',
                                     relief=tk.FLAT, padx=6, pady=6)
        self.preview_text.tag_configure('title',
            font=('Microsoft YaHei', 15, 'bold'), foreground='#2c3e50')
        self.preview_text.tag_configure('subtitle',
            font=('Microsoft YaHei', 11), foreground='#888888')
        self.preview_text.tag_configure('role_user',
            background='#e3f2fd', font=('Microsoft YaHei', 11, 'bold'))
        self.preview_text.tag_configure('role_assistant',
            background='#e8f5e9', font=('Microsoft YaHei', 11, 'bold'))
        self.preview_text.tag_configure('role_think',
            background='#f5f5f5', font=('Microsoft YaHei', 11, 'bold'))
        self.preview_text.tag_configure('role_search',
            background='#fff8e1', font=('Microsoft YaHei', 11, 'bold'))
        self.preview_text.tag_configure('separator', foreground='#cccccc')
        self.preview_text.tag_configure('body',
            font=('Microsoft YaHei', 11), foreground='#333333')
        pv_vsb = ttk.Scrollbar(preview_outer, orient='vertical',
                                command=self.preview_text.yview)
        self.preview_text.configure(yscrollcommand=pv_vsb.set)
        self.preview_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        pv_vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.preview_text.config(state='normal')
        self.preview_text.bind('<Button-1>', self._on_preview_click)
        self._show_placeholder()

        main_pw.add(left_frame, stretch='always')

        # ── 右侧 40%：对话列表 ──
        right_frame = tk.Frame(main_pw, bg=STYLE['root_bg'])
        tk.Label(right_frame, text='对话列表（单击预览）', font=STYLE['font_bold'],
                 bg=STYLE['root_bg'], fg=STYLE['title_fg']).pack(anchor='w', padx=2)
        tf = tk.Frame(right_frame, bg=STYLE['frame_bg'], relief=tk.SUNKEN, bd=1)
        tf.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        cols = ('title', 'created', 'updated', 'messages')
        self.tree = ttk.Treeview(tf, columns=cols, show='headings',
                                  selectmode='browse', height=12)
        self.tree.heading('title', text='对话标题')
        self.tree.heading('created', text='创建时间')
        self.tree.heading('updated', text='更新时间')
        self.tree.heading('messages', text='消息')
        self.tree.column('title', width=250, minwidth=100, anchor='w')
        self.tree.column('created', width=140, minwidth=70, anchor='center')
        self.tree.column('updated', width=140, minwidth=70, anchor='center')
        self.tree.column('messages', width=50, minwidth=40, anchor='center')
        style = ttk.Style()
        style.configure('Conv.Treeview', font=('Microsoft YaHei', 10))
        style.configure('Conv.Treeview.Heading', font=('Microsoft YaHei', 10, 'bold'))
        self.tree.configure(style='Conv.Treeview')
        self.tree.bind('<<TreeviewSelect>>', self._on_selection_changed)
        vsb = ttk.Scrollbar(tf, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        main_pw.add(right_frame, stretch='always')

        # 初始比例
        self.root.update_idletasks()
        total_w = self.root.winfo_width() or 920
        main_pw.sash_place(0, int(total_w * 0.6), 0)

        btn_frame = tk.Frame(right_frame, bg=STYLE['root_bg'])
        btn_frame.pack(fill=tk.X, pady=(6, 0))
        self.btn_sel = tk.Button(btn_frame, text='转换选中',
                                  command=self._on_convert_selected,
                                  bg=STYLE['btn_go'], fg=STYLE['btn_fg'],
                                  font=STYLE['font'], width=10, state='disabled')
        self.btn_sel.pack(side=tk.LEFT, padx=(0, 4))
        self.btn_all = tk.Button(btn_frame, text='转换全部',
                                  command=self._on_convert_all,
                                  bg=STYLE['btn_bg'], fg=STYLE['btn_fg'],
                                  font=STYLE['font'], width=10, state='disabled')
        self.btn_all.pack(side=tk.LEFT, padx=(0, 4))
        self.btn_open = tk.Button(btn_frame, text='打开目录',
                                   command=self._on_open_output,
                                   bg=STYLE['btn_bg'], fg=STYLE['btn_fg'],
                                   font=STYLE['font'], width=10, state='disabled')
        self.btn_open.pack(side=tk.LEFT, padx=(0, 4))
        self.btn_clear = tk.Button(btn_frame, text='清空列表',
                                    command=self._on_clear,
                                    bg=STYLE['btn_danger'], fg=STYLE['btn_fg'],
                                    font=STYLE['font'], width=10)
        self.btn_clear.pack(side=tk.LEFT, padx=(0, 4))

        # 状态栏
        tk.Label(self.root, textvariable=self.status_text, relief=tk.SUNKEN,
                 anchor=tk.W, font=STYLE['font'],
                 bg=STYLE['status_bg']).pack(fill=tk.X, side=tk.BOTTOM, ipady=2)

        self._enable_drag_drop()

    # ── 拖放 ──

    def _enable_drag_drop(self):
        import ctypes, os
        from ctypes import wintypes

        WM_DROPFILES = 0x0233
        HDROP = ctypes.c_void_p

        DragQueryFileW = ctypes.windll.shell32.DragQueryFileW
        DragQueryFileW.argtypes = [HDROP, wintypes.UINT, ctypes.c_wchar_p, wintypes.UINT]
        DragQueryFileW.restype = wintypes.UINT
        DragFinish = ctypes.windll.shell32.DragFinish
        DragFinish.argtypes = [HDROP]

        def _wnd_proc(hwnd, msg, wparam, lparam):
            if msg == WM_DROPFILES:
                hdrop = ctypes.cast(wparam, HDROP)
                buf = ctypes.create_unicode_buffer(260)
                DragQueryFileW(hdrop, 0, buf, 260)
                DragFinish(hdrop)
                self.root.after(0, self._handle_drop, buf.value)
                return 0
            return ctypes.windll.user32.CallWindowProcW(
                self._orig_wndproc, hwnd, msg, wparam, lparam
            )

        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_long, wintypes.HWND, wintypes.UINT, HDROP, wintypes.LPARAM)
        self._drop_func = WNDPROC(_wnd_proc)

        hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
        ctypes.windll.shell32.DragAcceptFiles(hwnd, True)

        SetWindowLongPtr = ctypes.windll.user32.SetWindowLongPtrW
        SetWindowLongPtr.restype = ctypes.c_void_p
        SetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        self._orig_wndproc = SetWindowLongPtr(
            hwnd, -4, ctypes.cast(self._drop_func, ctypes.c_void_p).value
        )

        CallWindowProcW = ctypes.windll.user32.CallWindowProcW
        CallWindowProcW.restype = ctypes.c_long
        CallWindowProcW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, HDROP, wintypes.LPARAM]

    def _handle_drop(self, path):
        import os
        if os.path.isdir(path):
            self.output_dir.set(path)
            self.btn_open.config(state='normal')
            self.status_text.set(f'已设置输出目录: {path}')
        elif path.lower().endswith('.json'):
            if self._processing:
                return
            self._set_processing(True)
            self.status_text.set('正在加载...')
            self._do_load_file(path)

    def _do_load_file(self, path):
        def task():
            try:
                convs = parse_deepseek_json(path)
                self.root.after(0, self._on_data_loaded, path, convs)
            except Exception as e:
                self.root.after(0, self._show_error, str(e))
        threading.Thread(target=task, daemon=True).start()

    # ── 事件 ──

    def _on_load_file(self):
        if self._processing:
            return
        path = filedialog.askopenfilename(
            title='选择 DeepSeek JSON 导出文件',
            filetypes=[('JSON 文件', '*.json'), ('所有文件', '*.*')],
        )
        if not path:
            return
        self._set_processing(True)
        self.status_text.set('正在加载...')
        self._do_load_file(path)

    def _on_data_loaded(self, path: str, convs: List[Conversation]):
        self.input_file.set(path)
        self.conversations = convs
        self._populate_tree()
        self._set_processing(False)
        self.status_text.set(f'已加载 {len(convs)} 条会话')
        if not convs:
            messagebox.showinfo('提示', '未从文件中解析出有效的会话记录。')

    def _on_select_output(self):
        path = filedialog.askdirectory(title='选择 Markdown 输出目录')
        if path:
            self.output_dir.set(path)
            self.btn_open.config(state='normal')

    def _on_open_output(self):
        path = self.output_dir.get()
        if path:
            Path(path).mkdir(parents=True, exist_ok=True)
            import os
            os.startfile(path)

    def _on_clear(self):
        if self._processing:
            return
        if self.conversations:
            if not messagebox.askyesno('确认', '清空当前已加载的对话列表？'):
                return
        self.conversations.clear()
        self._selected_conv = None
        self._msg_checks = []
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.input_file.set('')
        self.output_dir.set('')
        self.btn_open.config(state='disabled')
        self.status_text.set('就绪')
        self._show_placeholder()
        self._update_buttons()

    def _on_selection_changed(self, event=None):
        self._update_buttons()
        sel = self.tree.selection()
        if not sel:
            self._selected_conv = None
            self._msg_checks = []
            self._show_placeholder()
            self.btn_export.config(state='disabled')
            return
        idx = list(self.tree.get_children()).index(sel[0])
        self._selected_conv = self.conversations[idx]
        n = len(self._selected_conv.messages)
        self._msg_checks = [True] * n
        self.btn_export.config(state='normal')
        self._update_preview()

    def _update_preview(self):
        if not self._selected_conv:
            self._show_placeholder()
            return
        try:
            self.preview_text.config(state='normal')
            self.preview_text.delete('1.0', tk.END)
            conv = self._selected_conv
            lines = []

            lines.append(f'# {conv.title}')
            lines.append('')
            if conv.created_at and conv.updated_at:
                c = _format_timestamp(conv.created_at)
                u = _format_timestamp(conv.updated_at)
                lines.append(f'{c}  —  {u}')
                lines.append('')

            self._visible_indices = []
            first_visible = True
            for i, msg in enumerate(conv.messages):
                if not self._msg_checks[i]:
                    continue
                if not self._role_filters.get(msg.role, True):
                    continue
                self._visible_indices.append(i)
                if not first_visible:
                    lines.append('\u2500' * 64)
                    lines.append('')
                first_visible = False

                chk = '\u2611'
                role_icon = {'user': '\U0001f464', 'assistant': '\U0001f916',
                             'think': '\U0001f4ad', 'search': '\U0001f50d'}.get(msg.role, '\u2753')
                role_label = msg.role.title()
                ts = _format_timestamp(msg.timestamp)

                lines.append(f'{chk} {role_icon} {role_label} — {ts}')
                lines.append('')
                lines.append(msg.content)

            lines.append('')
            text = '\n'.join(lines)
            self.preview_text.insert('1.0', text)
            self._apply_preview_tags(len(lines))
            self.preview_text.see('1.0')
        except Exception as e:
            self.preview_text.delete('1.0', tk.END)
            self.preview_text.insert('1.0', f'（预览生成失败: {e}）')

    def _on_preview_click(self, event):
        """Handle click in preview - toggle ☐/☑ on message header lines."""
        if not self._selected_conv or not self._msg_checks:
            return
        idx_tuple = self.preview_text.index('@%d,%d' % (event.x, event.y))
        try:
            char = self.preview_text.get(idx_tuple, '%s+1c' % idx_tuple)
        except tk.TclError:
            return
        if char not in ('\u2610', '\u2611'):
            return
        before = self.preview_text.get('1.0', idx_tuple)
        vis_idx = before.count('\u2610') + before.count('\u2611')
        if 0 <= vis_idx < len(self._visible_indices):
            real_idx = self._visible_indices[vis_idx]
            self._msg_checks[real_idx] = not self._msg_checks[real_idx]
            self._update_preview()

    def _apply_preview_tags(self, line_count: int):
        for i in range(1, line_count + 1):
            start = f'{i}.0'
            end = f'{i}.end'
            line = self.preview_text.get(start, end)

            if line.startswith('# '):
                self.preview_text.tag_add('title', start, end)
            elif line.startswith('\U0001f464'):
                self.preview_text.tag_add('role_user', start, end)
            elif line.startswith('\U0001f916'):
                self.preview_text.tag_add('role_assistant', start, end)
            elif line.startswith('\U0001f4ad'):
                self.preview_text.tag_add('role_think', start, end)
            elif line.startswith('\U0001f50d'):
                self.preview_text.tag_add('role_search', start, end)
            elif line.startswith('\u2500'):
                self.preview_text.tag_add('separator', start, end)
            elif '\u2014' in line and len(line) < 70:
                self.preview_text.tag_add('subtitle', start, end)
            elif line.strip():
                self.preview_text.tag_add('body', start, end)

    def _show_placeholder(self):
        self.preview_text.config(state='normal')
        self.preview_text.delete('1.0', tk.END)
        self.preview_text.insert('1.0', '请从右侧列表选择一条对话')
        self.preview_text.config(state='disabled')

    def _on_filter_change(self):
        if not self._selected_conv:
            return
        for role, var in self._filter_vars.items():
            self._role_filters[role] = var.get()
        self._update_preview()

    def _on_filter_all(self):
        for role, var in self._filter_vars.items():
            var.set(True)
            self._role_filters[role] = True
        if self._selected_conv:
            self._msg_checks = [True] * len(self._selected_conv.messages)
        self._update_preview()

    def _on_export_selected(self):
        if self._processing:
            return
        out = self.output_dir.get()
        if not out:
            messagebox.showwarning('提示', '请先选择输出目录')
            return
        if not self._selected_conv:
            return
        raw = self.preview_text.get('1.0', tk.END).strip()
        if not raw or raw == '请从右侧列表选择一条对话':
            return
        # Strip checkbox chars
        clean = raw.replace('\u2610', '').replace('\u2611', '')
        # Add YAML frontmatter for Obsidian compatibility
        conv = self._selected_conv
        lines = [
            '---',
            f'title: {conv.title}',
            f'created: {conv.created_at}',
            f'updated: {conv.updated_at}',
            f'exported: {datetime.now().strftime("%Y-%m-%d %H:%M")}',
            '---',
            '',
            clean,
        ]
        md = '\n'.join(lines)
        try:
            fname = safe_filename(conv)
            out_path = Path(out) / fname
            out_path.write_text(md, encoding='utf-8')
            self.status_text.set(f'已导出到 {fname}')
            messagebox.showinfo('完成', f'已导出当前预览到:\n{out_path}')
        except Exception as e:
            messagebox.showerror('导出失败', str(e))

    def _on_convert_selected(self):
        if self._processing:
            return
        out = self.output_dir.get()
        if not out:
            messagebox.showwarning('提示', '请先选择输出目录')
            return
        indices = [list(self.tree.get_children()).index(iid)
                   for iid in self.tree.selection()]
        convs = [self.conversations[i] for i in indices]
        if not convs:
            return
        self._start_convert(convs, out)

    def _on_convert_all(self):
        if self._processing:
            return
        out = self.output_dir.get()
        if not out:
            messagebox.showwarning('提示', '请先选择输出目录')
            return
        if not self.conversations:
            return
        self._start_convert(self.conversations, out)

    def _start_convert(self, convs: List[Conversation], out_dir: str):
        self._set_processing(True)
        threading.Thread(target=self._do_convert, args=(convs, out_dir),
                         daemon=True).start()

    def _do_convert(self, convs: List[Conversation], out_dir: str):
        total = len(convs)
        success = 0
        errors = []
        for i, conv in enumerate(convs):
            try:
                md = conversation_to_markdown(conv)
                fname = safe_filename(conv)
                out_path = Path(out_dir) / fname
                out_path.write_text(md, encoding='utf-8')
                success += 1
                self.root.after(0, self.status_text.set,
                                f'转换中 ({i+1}/{total}): {conv.title}')
            except Exception as e:
                errors.append(f'{conv.title}: {e}')
                self.root.after(0, self.status_text.set,
                                f'转换失败 ({i+1}/{total}): {conv.title}')
        self.root.after(0, self._on_convert_done, success, total, errors)

    def _on_convert_done(self, success: int, total: int, errors: List[str]):
        self._set_processing(False)
        out = self.output_dir.get()
        if errors:
            msg = f'成功 {success}/{total}，失败 {len(errors)} 条。\n' + '\n'.join(errors[:5])
            messagebox.showwarning('部分完成', msg)
        else:
            messagebox.showinfo('完成', f'成功转换 {success} 条会话到:\n{out}')
        self.status_text.set(f'完成！成功 {success}/{total}')

    def _on_close(self):
        if self.conversations and not self._processing:
            if not messagebox.askyesno('确认', '确定要退出吗？'):
                return
        self.root.destroy()

    def _show_about(self):
        messagebox.showinfo(
            '关于 MarkSeek',
            'MarkSeek v1.0.0\n\n'
            'DeepSeek 历史会话 → Obsidian Markdown 转换器\n\n'
            '将 DeepSeek 导出的 JSON 会话文件\n'
            '转换为 Obsidian 兼容的 Markdown 笔记。\n\n'
            '零第三方依赖，仅需 Python 3.8+ 标准库。',
        )

    # ── 辅助 ──
    def _populate_tree(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for conv in self.conversations:
            c = _format_timestamp(conv.created_at)
            u = _format_timestamp(conv.updated_at)
            self.tree.insert('', tk.END, values=(
                conv.title, c, u, str(len(conv.messages)),
            ))
        self._update_buttons()

    def _update_buttons(self):
        sel = bool(self.tree.selection())
        has_data = bool(self.conversations)
        self.btn_sel.config(state='normal' if (sel and not self._processing) else 'disabled')
        self.btn_all.config(state='normal' if (has_data and not self._processing) else 'disabled')
        self.btn_clear.config(state='normal' if (has_data and not self._processing) else 'disabled')

    def _set_processing(self, busy: bool):
        self._processing = busy
        self._update_buttons()

    def _show_error(self, text: str):
        self._set_processing(False)
        self.status_text.set(f'错误: {text}')
        messagebox.showerror('错误', text)


# ═══════════════════════ Main ═══════════════════════

def main():
    root = tk.Tk()
    app = MarkSeekApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()
