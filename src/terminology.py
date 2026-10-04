"""Local terminology notebook; separate from the disposable translation history."""
from __future__ import annotations

import csv
import html
import sqlite3
from contextlib import contextmanager
from pathlib import Path

FIELDS = ('term', 'meaning', 'domain', 'context', 'notes')


class TermStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS terms (
                id INTEGER PRIMARY KEY, term TEXT NOT NULL, meaning TEXT NOT NULL,
                domain TEXT NOT NULL, context TEXT NOT NULL, notes TEXT NOT NULL,
                normalized_term TEXT NOT NULL, normalized_domain TEXT NOT NULL,
                created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(normalized_term, normalized_domain))''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def save(self, data: dict, item_id=None):
        values = {k: str(data.get(k, '')).strip() for k in FIELDS}
        if not values['term'] or not values['meaning']:
            raise ValueError('请填写术语和释义。')
        if len(values['term']) > 200:
            raise ValueError('术语请控制在 200 字以内；长句请放在原文语境中。')
        norm = lambda s: ' '.join(s.casefold().split())
        args = [values[k] for k in FIELDS] + [norm(values['term']), norm(values['domain'])]
        try:
            with self.connect() as db:
                if item_id is None:
                    cur = db.execute('INSERT INTO terms(term,meaning,domain,context,notes,normalized_term,normalized_domain) VALUES(?,?,?,?,?,?,?)', args)
                    return cur.lastrowid
                cur = db.execute('UPDATE terms SET term=?,meaning=?,domain=?,context=?,notes=?,normalized_term=?,normalized_domain=?,updated=CURRENT_TIMESTAMP WHERE id=?', args+[item_id])
                if cur.rowcount != 1:
                    raise ValueError('该术语不存在，请刷新后重试。')
                return item_id
        except sqlite3.IntegrityError as exc:
            raise ValueError('该学科下已收藏同名术语，请在术语库中搜索并编辑；不会覆盖已有内容。') from exc

    def search(self, query=''):
        with self.connect() as db:
            rows = [dict(r) for r in db.execute('SELECT * FROM terms ORDER BY updated DESC,id DESC')]
        words = query.casefold().split()
        return [r for r in rows if all(w in ' '.join(r[k] for k in FIELDS).casefold() for w in words)]

    def get(self, item_id):
        with self.connect() as db:
            row = db.execute('SELECT * FROM terms WHERE id=?', (item_id,)).fetchone()
            return dict(row) if row else None

    def export(self, path: Path, query=''):
        rows = self.search(query)
        # Prevent spreadsheet formula execution when opened in Excel.
        def safe(value):
            return "'"+value if value.lstrip().startswith(('=', '+', '-', '@')) else value
        with path.open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['术语', '释义', '学科', '原文语境', '备注'])
            writer.writerows([safe(r[k]) for k in FIELDS] for r in rows)
        return len(rows)

    def export_anki(self, path: Path, query=''):
        """导出两面卡片；按 Anki 官方文本格式写出，不直接修改 Anki 数据库。"""
        rows = self.search(query)

        def field(value):
            # 原文可能包含 HTML 或公式，必须先转义，再添加受控的换行标签。
            return html.escape(value, quote=True).replace('\r\n', '\n').replace('\r', '\n').replace('\n', '<br>').replace('\t', '    ')

        with path.open('w', encoding='utf-8', newline='') as stream:
            stream.write('#separator:Tab\n#html:true\n#tags:paper-translator\n#columns:Front\tBack\n')
            writer = csv.writer(stream, delimiter='\t', lineterminator='\n')
            for row in rows:
                # 将学科放在首字段，避免同一术语的不同学科义项在 Anki 合并。
                front = field(row['term'])
                if row['domain']:
                    front += '<br><small>' + field(row['domain']) + '</small>'
                back = field(row['meaning'])
                for key, label in (('context', '原文语境'), ('notes', '备注')):
                    if row[key]:
                        back += '<br><br>' + label + '：<br>' + field(row[key])
                writer.writerow([front, back])
        return len(rows)


def term_draft(source, translation):
    """Draft only: user reviews the term and translation before saving."""
    term = source.strip() if len(source.strip()) <= 200 and '\n' not in source and len(source.split()) <= 12 else ''
    meaning = translation
    for prefix in ('核心义：', '译文：'):
        if translation.startswith(prefix):
            meaning = translation.split('\n', 1)[0][len(prefix):]
            break
    return dict(term=term, meaning=meaning, domain='', context=source, notes=translation if meaning != translation else '')
