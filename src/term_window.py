from pathlib import Path
import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from .terminology import TermStore, term_draft
from .config import APP_DIR


class TermWindow:
    def __init__(self, app):
        self.app = app
        self.window = None
        self.editor = None
        self.store = None
        self._open_windows = set()
        self.candidate_window = None

    def show_candidates(self):
        if self.candidate_window is not None and self.candidate_window.winfo_exists():
            self.candidate_window.lift()
            self.refresh_candidates()
            return
        self.app.popup.withdraw()
        win = self.candidate_window = tk.Toplevel(self.app.root)
        self.track(win)
        win.title('句中专业术语 · 勾选收藏')
        win.geometry('850x440')
        win.minsize(700, 380)
        body = ttk.Frame(win, padding=16)
        body.pack(fill='both', expand=True)
        self.candidate_status = ttk.Label(body, wraplength=760)
        self.candidate_status.pack(fill='x')
        bar = ttk.Frame(body)
        bar.pack(side='bottom', fill='x', pady=10)
        ttk.Button(bar, text='收藏勾选术语', command=self.save_candidates).pack(side='right')
        ttk.Label(bar, text='点击首列勾选；双击术语可先编辑再收藏').pack(side='left')
        self.candidate_tree = ttk.Treeview(body, columns=('check','term','meaning','domain'), show='headings', height=8)
        for key, title, width in [('check','选择',45),('term','原文术语',190),('meaning','语境释义',350),('domain','学科',110)]:
            self.candidate_tree.heading(key,text=title)
            self.candidate_tree.column(key,width=width,minwidth=40)
        self.candidate_tree.pack(fill='both', expand=True, pady=10)
        self.candidate_tree.bind('<ButtonRelease-1>', self.toggle_candidate)
        self.candidate_tree.bind('<Double-1>', self.edit_candidate)
        self.refresh_candidates()

    def refresh_candidates(self):
        if self.candidate_window is None or not self.candidate_window.winfo_exists():
            return
        self.candidate_rows = list(self.app.term_candidates)
        self.candidate_tree.delete(*self.candidate_tree.get_children())
        for i, r in enumerate(self.candidate_rows):
            self.candidate_tree.insert('', 'end', iid=str(i), values=('☐',r['term'],r['meaning'],r['domain']))
        self.candidate_status.config(text=self.app.term_status + ('' if self.candidate_rows else '；暂无可收藏候选'))

    def toggle_candidate(self, event):
        row = self.candidate_tree.identify_row(event.y)
        if row and self.candidate_tree.identify_column(event.x) == '#1':
            current = self.candidate_tree.set(row, 'check')
            self.candidate_tree.set(row, 'check', '☑' if current == '☐' else '☐')

    def edit_candidate(self, event):
        row = self.candidate_tree.identify_row(event.y)
        if row:
            self.edit(self.candidate_rows[int(row)])

    def save_candidates(self):
        if not self.ready():
            return
        saved, errors = 0, []
        for row in self.candidate_tree.get_children():
            if self.candidate_tree.set(row, 'check') != '☑':
                continue
            try:
                self.store.save(self.candidate_rows[int(row)])
                saved += 1
                self.candidate_tree.set(row, 'check', '☐')
            except (ValueError, OSError, sqlite3.Error) as exc:
                errors.append(str(exc))
        self.refresh()
        messagebox.showinfo('术语收藏', f'已保存 {saved} 条。' + ('\n'+ '\n'.join(set(errors)) if errors else ''), parent=self.candidate_window)

    def busy(self):
        # Called by the mouse listener: do not invoke Tk from its thread.
        return bool(self._open_windows)

    def track(self, win):
        self._open_windows.add(id(win))
        win.bind('<Destroy>', lambda e: self._open_windows.discard(id(win)) if e.widget is win else None)

    def ready(self):
        try:
            if self.store is None:
                self.store = TermStore(APP_DIR / 'terms.sqlite3')
            return True
        except (OSError, sqlite3.Error) as exc:
            messagebox.showerror('术语库无法打开', f'本地术语库无法打开，原文件未被清空。\n{exc}', parent=self.app.root)
            return False

    def show(self):
        if not self.ready():
            return
        if self.window is not None and self.window.winfo_exists():
            self.window.deiconify()
            self.window.lift()
            self.refresh()
            return
        win = self.window = tk.Toplevel(self.app.root)
        self.track(win)
        win.title('专业术语库 · 论文划词翻译')
        win.geometry('880x590')
        win.minsize(700, 480)
        body = ttk.Frame(win, padding=18)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='专业术语库', font=('Microsoft YaHei UI', 18, 'bold')).pack(anchor='w')
        ttk.Label(body, text='按学科整理释义和原文语境 · 仅保存在本机 · 不随翻译历史清空').pack(anchor='w', pady=(5, 12))
        toolbar = ttk.Frame(body)
        toolbar.pack(fill='x')
        self.query = tk.StringVar()
        ttk.Label(toolbar, text='搜索').pack(side='left')
        ttk.Entry(toolbar, textvariable=self.query).pack(side='left', fill='x', expand=True, padx=8)
        ttk.Button(toolbar, text='新增术语', command=lambda: self.edit()).pack(side='left', padx=3)
        ttk.Button(toolbar, text='编辑选中', command=self.edit_selected).pack(side='left', padx=3)
        export_menu = ttk.Menubutton(toolbar, text='导出')
        menu = tk.Menu(export_menu, tearoff=False)
        menu.add_command(label='CSV 表格', command=self.export)
        menu.add_command(label='Anki 卡片', command=self.export_anki)
        export_menu.configure(menu=menu)
        export_menu.pack(side='left', padx=3)
        area = ttk.Frame(body)
        area.pack(fill='both', expand=True, pady=12)
        self.tree = ttk.Treeview(area, columns=('term', 'meaning', 'domain'), show='headings', selectmode='browse')
        for key, title, width in [('term', '术语', 170), ('meaning', '释义', 300), ('domain', '学科', 100)]:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, minwidth=70)
        scroll = ttk.Scrollbar(area, orient='vertical', command=self.tree.yview)
        horizontal = ttk.Scrollbar(area, orient='horizontal', command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        horizontal.pack(side='bottom', fill='x')
        scroll.pack(side='right', fill='y')
        self.tree.pack(side='left', fill='both', expand=True)
        self.details = tk.Text(body, height=6, wrap='word', font=('Microsoft YaHei UI', 10), state='disabled')
        self.details.pack(fill='x')
        self.count = ttk.Label(body)
        self.count.pack(side='bottom', anchor='w', pady=(8, 0), before=body.winfo_children()[0])
        self.tree.bind('<<TreeviewSelect>>', self.preview)
        self.tree.bind('<Double-1>', lambda event: self.edit_selected())
        self.query.trace_add('write', lambda *_: self.refresh())
        self.refresh()

    def refresh(self):
        if self.window is None or not self.window.winfo_exists():
            return
        try:
            rows = self.store.search(self.query.get())
            self.tree.delete(*self.tree.get_children())
            for r in rows:
                self.tree.insert('', 'end', iid=str(r['id']), values=(r['term'], r['meaning'].replace('\n', ' '), r['domain'] or '未分类'))
            self.count.config(text=f'当前显示 {len(rows)} 条 · 可搜索术语、释义、学科、语境和备注')
            self.preview()
        except sqlite3.Error as exc:
            messagebox.showerror('读取失败', str(exc), parent=self.window)

    def preview(self, event=None):
        selected = self.tree.selection()
        row = self.store.get(int(selected[0])) if selected else None
        text = f"原文语境：\n{row['context']}\n\n备注：\n{row['notes']}" if row else '尚无选中术语。翻译后点击“收藏术语”，或使用“新增术语”。'
        self.details.configure(state='normal')
        self.details.delete('1.0', 'end')
        self.details.insert('1.0', text)
        self.details.configure(state='disabled')

    def collect(self):
        if not self.app.current_source or not self.app.current_translation:
            messagebox.showinfo('收藏术语', '请先完成一次翻译，再收藏需要整理的术语。', parent=self.app.root)
            return
        self.app.popup.withdraw()
        self.edit(term_draft(self.app.current_source, self.app.current_translation))

    def edit_selected(self):
        selected = self.tree.selection()
        if selected:
            self.edit(self.store.get(int(selected[0])))

    def edit(self, row=None):
        if not self.ready():
            return
        if self.editor is not None and self.editor.winfo_exists():
            self.editor.lift()
            return
        row = row or {}
        win = self.editor = tk.Toplevel(self.app.root)
        self.track(win)
        win.title('编辑术语' if row.get('id') else '收藏专业术语')
        win.geometry('620x640')
        win.minsize(560, 600)
        body = ttk.Frame(win, padding=20)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='核对释义后保存；同一术语可以按不同学科分别整理。', wraplength=550).pack(anchor='w', pady=(0, 12))
        fields = {}
        for key, label in [('term', '术语 *'), ('meaning', '释义 *'), ('domain', '学科 / 分类'), ('context', '原文语境'), ('notes', '备注 / 阅读提示')]:
            ttk.Label(body, text=label).pack(anchor='w', pady=(7, 3))
            if key in ('term', 'domain'):
                widget = ttk.Entry(body)
                widget.insert(0, row.get(key, ''))
                widget.pack(fill='x')
            else:
                widget = tk.Text(body, height=3, wrap='word', font=('Microsoft YaHei UI', 10))
                widget.insert('1.0', row.get(key, ''))
                widget.pack(fill='both', expand=True)
            fields[key] = widget
        bar = ttk.Frame(body)
        bar.pack(side='bottom', fill='x', pady=(15, 0), before=body.winfo_children()[0])
        def save():
            data = {k: widget.get('1.0', 'end-1c') if isinstance(widget, tk.Text) else widget.get() for k, widget in fields.items()}
            try:
                self.store.save(data, row.get('id'))
            except (ValueError, OSError, sqlite3.Error) as exc:
                messagebox.showerror('未保存', str(exc), parent=win)
                return
            win.destroy()
            self.show()
        ttk.Button(bar, text='取消', command=win.destroy).pack(side='right')
        ttk.Button(bar, text='保存到术语库', command=save).pack(side='right', padx=8)
        fields['term'].focus_set()
        win.lift()

    def export(self):
        path = filedialog.asksaveasfilename(parent=self.window, title='导出当前搜索结果', defaultextension='.csv', initialfile='专业术语.csv', filetypes=[('CSV 表格', '*.csv')])
        if not path:
            return
        try:
            count = self.store.export(Path(path), self.query.get())
            messagebox.showinfo('导出完成', f'已导出 {count} 条术语，可用 Excel 打开。', parent=self.window)
        except (OSError, sqlite3.Error) as exc:
            messagebox.showerror('导出失败', str(exc), parent=self.window)

    def export_anki(self):
        path = filedialog.asksaveasfilename(parent=self.window, title='导出 Anki 卡片',
            defaultextension='.txt', initialfile='专业术语-Anki.txt',
            filetypes=[('Anki 制表符文本', '*.txt')])
        if not path:
            return
        try:
            count = self.store.export_anki(Path(path), self.query.get())
            messagebox.showinfo('导出完成', f'已导出 {count} 张卡片。', parent=self.window)
        except (OSError, sqlite3.Error) as exc:
            messagebox.showerror('导出失败', str(exc), parent=self.window)
