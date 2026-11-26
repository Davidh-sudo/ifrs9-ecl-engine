"""交互式 SQL 练习器 —— 在这里敲 SQL，立刻看结果。

用法（二选一）：
    双击 sql_lab\start.bat
    或在项目根目录 01-ifrs9-ecl-engine 下：python sql_lab/practice.py

进入后：
    sql> SELECT * FROM loans LIMIT 3;   单行写完，分号 ; 结尾回车执行
    多行写法：回车换行继续写，空行回车 = 执行
    sql> show                           列出全部 15 道题
    sql> show 6                         显示第 6 题题目
    sql> answer 6                       显示第 6 题参考答案（先自己写再看）
    sql> tables                         显示四张表的字段
    sql> cancel                         放弃当前没写完的 SQL，重新来
    sql> quit                           退出
"""
from __future__ import annotations

import pathlib
import re
import sqlite3

HERE = pathlib.Path(__file__).resolve().parent
DB = HERE / "creditrisk.db"

EXIT_WORDS = {"quit", "exit", "q"}


def _clean_sql(lines: list[str]) -> str:
    # 保留 SQL 与嵌入的结果注释（-- 结果：...），answer N 才能同时展示两者
    keep = [l for l in lines if l.strip()]
    return "\n".join(keep).strip()


def load_exercises() -> dict[str, str]:
    """把 exercises.sql 里的 '-- Qn. 描述' 解析成 {Qn: 描述文本}。"""
    text = (HERE / "exercises.sql").read_text(encoding="utf-8")
    out: dict[str, str] = {}
    cur = ""
    buf: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^\s*--\s*(Q\d+)\.\s*(.*)$", line)
        if m:
            if cur:
                out[cur] = "\n".join(buf).strip()
            cur = m.group(1)
            buf = [m.group(2)]
        elif cur and line.strip().startswith("--"):
            buf.append(line.strip().lstrip("-").strip())
    if cur:
        out[cur] = "\n".join(buf).strip()
    return out


def load_answers() -> dict[str, str]:
    """把 solutions.sql 里 '-- Qn' 之后的 SQL 解析成 {Qn: 答案文本}。"""
    text = (HERE / "solutions.sql").read_text(encoding="utf-8")
    out: dict[str, str] = {}
    cur: str | None = None
    buf: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^\s*--\s*(Q\d+)\s*$", line)
        if m:
            if cur:
                out[cur] = _clean_sql(buf)
            cur = m.group(1)
            buf = []
        elif cur is not None:
            buf.append(line)
    if cur:
        out[cur] = _clean_sql(buf)
    return out


def show_tables(con: sqlite3.Connection) -> None:
    for (name,) in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ):
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({name})")]
        print(f"  {name:<10} " + ", ".join(cols))


def print_result(con: sqlite3.Connection, sql: str) -> None:
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description] if cur.description else []
    rows = cur.fetchall()
    if not cols:
        print(f"  (返回 {len(rows)} 行)")
        for r in rows[:10]:
            print("  " + str(r))
        return
    str_rows = [[("" if v is None else str(v)) for v in r] for r in rows[:10]]
    widths = [len(c) for c in cols]
    for r in str_rows:
        for i, v in enumerate(r):
            widths[i] = max(widths[i], len(v))
    print("  " + "  ".join(c.ljust(widths[i]) for i, c in enumerate(cols)))
    print("  " + "  ".join("-" * w for w in widths))
    for r in str_rows:
        print("  " + "  ".join(v.ljust(widths[i]) for i, v in enumerate(r)))
    if len(rows) > 10:
        print(f"  ... (共 {len(rows)} 行，仅显示前 10 行)")


def _run(con: sqlite3.Connection, sql: str) -> None:
    try:
        print_result(con, sql)
    except Exception as e:  # noqa: BLE001
        print(f"  [执行出错] {e}")
    print()


def print_help() -> None:
    print("怎么写 SQL：")
    print("  单行：写完以分号 ; 结尾回车执行")
    print("  多行：回车换行继续写，空行回车 = 执行")
    print("常用命令：")
    print("  show       列出全部 15 道题")
    print("  show N     看第 N 题（如 show 2）")
    print("  answer N   看第 N 题参考答案（先自己写再看）")
    print("  tables     查看表结构")
    print("  cancel     放弃当前没写完的 SQL，重新来")
    print("  quit       退出")


def main() -> None:
    if not DB.exists():
        print("还没有数据库。先在项目根目录运行：  python sql_lab/build_db.py --loans 3000")
        return

    con = sqlite3.connect(DB)
    exercises = load_exercises()
    answers = load_answers()

    print("=" * 60)
    print("SQL 练习器 · 数据来自 IFRS 9 项目")
    print("=" * 60)
    print("四张表：")
    show_tables(con)
    print()
    print_help()
    print()

    buf: list[str] = []
    prompt = "sql> "
    hinted = False

    while True:
        try:
            line = input(prompt)
        except (EOFError, KeyboardInterrupt):
            print()
            break

        s = line.strip()
        low = s.lower()

        # quit 任何状态下都退出
        if low in EXIT_WORDS:
            break

        # cancel 任何状态下都能放弃没写完的输入
        if low == "cancel":
            if buf:
                buf.clear()
                prompt = "sql> "
                print("  已放弃未完成的输入。\n")
            else:
                print("  当前没有未完成的输入。\n")
            continue

        # show / tables / help / show N / answer N 是命令，永远不当作 SQL
        special, arg = None, ""
        if low == "tables":
            special = "tables"
        elif low == "show":
            special = "show"
        elif low == "help":
            special = "help"
        else:
            m = re.match(r"^show\s+(?:q)?0*(\d+)$", low)
            if m:
                special, arg = "show_n", m.group(1)
            else:
                m = re.match(r"^answer\s+(?:q)?0*(\d+)$", low)
                if m:
                    special, arg = "answer_n", m.group(1)

        if special is not None:
            if buf:
                buf.clear()
                prompt = "sql> "
                print("  （已放弃未完成的输入）")
            if special == "tables":
                show_tables(con)
            elif special == "show":
                for k, v in exercises.items():
                    print(f"  {k}: {v.splitlines()[0] if v else ''}")
            elif special == "help":
                print_help()
            elif special == "show_n":
                k = "Q" + arg
                if k in exercises:
                    print(f"  [{k}]")
                    print("  " + exercises[k].replace("\n", "\n  "))
                else:
                    print(f"  没有 {k} 这道题")
            elif special == "answer_n":
                k = "Q" + arg
                if k in answers:
                    print(f"  [{k}] 参考答案（看完自己重写一遍）：")
                    print("  " + answers[k].replace("\n", "\n  "))
                else:
                    print(f"  没有 {k} 的答案")
            print()
            continue

        # 空行：有未完成的输入就执行它
        if not s:
            if buf:
                sql = " ".join(buf).strip()
                buf.clear()
                prompt = "sql> "
                if sql:
                    _run(con, sql)
            continue

        buf.append(line)
        if not hinted and len(buf) == 1 and ";" not in line:
            print("  （多行模式：空行回车 = 执行；cancel 放弃重写）")
            hinted = True

        joined = " ".join(buf)
        if ";" in joined:
            for seg in joined.split(";"):
                seg = seg.strip()
                if seg:
                    _run(con, seg)
            buf.clear()
            prompt = "sql> "
            print()

    con.close()
    print("已退出，下次见。")


if __name__ == "__main__":
    main()
