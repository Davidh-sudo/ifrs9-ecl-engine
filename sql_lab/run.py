"""运行 solutions.sql 里的全部题目，逐题打印结果，方便核对。

用法：python sql_lab/run.py
只跑某几题：python sql_lab/run.py --q 6 10 13
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sqlite3

HERE = pathlib.Path(__file__).resolve().parent


def _split_solutions(text: str) -> list[tuple[str, str]]:
    """按 ';' 切分，并抓取每题前面的 '-- Qn' 标签。"""
    blocks = []
    cur_label = ""
    buf = []
    for line in text.splitlines():
        m = re.match(r"^\s*--\s*(Q\d+)", line)
        if m:
            if buf:
                blocks.append((cur_label, "\n".join(buf).strip()))
            cur_label = m.group(1)
            buf = []
        else:
            buf.append(line)
    if buf:
        blocks.append((cur_label, "\n".join(buf).strip()))
    # 按 ';' 拆分出真正的语句
    out = []
    for label, block in blocks:
        for stmt in block.split(";"):
            stmt = stmt.strip()
            if stmt and not stmt.startswith("--"):
                out.append((label, stmt))
    return out


def _fmt(con: sqlite3.Connection, stmt: str) -> str:
    cur = con.execute(stmt)
    cols = [d[0] for d in cur.description] if cur.description else []
    rows = cur.fetchmany(8)
    lines = []
    if cols:
        # 每列按内容对齐
        str_rows = [[("" if v is None else str(v)) for v in r] for r in rows]
        widths = [len(c) for c in cols]
        for r in str_rows:
            for i, v in enumerate(r):
                widths[i] = max(widths[i], len(v))
        header = "  ".join(c.ljust(widths[i]) for i, c in enumerate(cols))
        lines.append(header)
        lines.append("  ".join("-" * w for w in widths))
        for r in str_rows:
            lines.append("  ".join(v.ljust(widths[i]) for i, v in enumerate(r)))
    else:
        for r in rows:
            lines.append(str(r))
    if len(rows) == 8:
        lines.append("  ... (仅显示前 8 行)")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--q", nargs="*", type=str, default=[], help="只跑指定题号，如 --q 6 10")
    args = ap.parse_args()

    db = HERE / "creditrisk.db"
    if not db.exists():
        raise SystemExit("先运行  python sql_lab/build_db.py  生成数据库")

    text = (HERE / "solutions.sql").read_text(encoding="utf-8")
    blocks = _split_solutions(text)
    con = sqlite3.connect(db)

    # 统一题号格式：--q 3 和 --q Q3 都能匹配标签 "Q3"
    want = {("Q" + str(int(x))) if x.isdigit() else x.upper() for x in args.q}

    for label, stmt in blocks:
        if want and label not in want:
            continue
        print(f"\n===== {label} =====")
        try:
            print(_fmt(con, stmt))
        except Exception as e:  # noqa: BLE001
            print(f"  [执行出错] {e}")
    con.close()


if __name__ == "__main__":
    main()
