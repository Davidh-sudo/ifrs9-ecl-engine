"""把 IFRS 9 项目里已经生成的数据落地成 SQLite 数据库，供 SQL 练习使用。

为什么要做这一步：
1. 银行/消金的风控数据真实地躺在数据库里，日常取数靠 SQL，不靠读 CSV；
2. 用 SQLite（Python 自带，零安装）就能练到风控岗最核心的三板斧——
   多表关联(JOIN) + 聚合分组(GROUP BY) + 窗口函数(WINDOW)；
3. 数据和项目是同一套，练 SQL 的同时又加深了对 IFRS 9 数据结构的理解。

运行：python sql_lab/build_db.py --loans 3000
生成：sql_lab/creditrisk.db（四张表 loans / monthly / defaults / macro）
"""
from __future__ import annotations

import argparse
import pathlib
import sqlite3
import sys

import pandas as pd

# 让脚本无论从哪个目录运行都能找到同级的 creditrisk 包
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from creditrisk.simulate import macro_dataset, static_attributes, simulate_panel
from creditrisk.features import add_behavior_features

HERE = pathlib.Path(__file__).resolve().parent


def build(n_loans: int = 3000, seed: int = 42, db_path: str | None = None) -> str:
    db_path = db_path or str(HERE / "creditrisk.db")

    macro = macro_dataset()
    attrs = static_attributes(n_loans, seed=7)
    panel, defaults = simulate_panel(attrs, macro, seed=seed)
    panel = add_behavior_features(panel)

    # 四张表，列名与项目代码完全一致，方便对照着看
    loans = attrs[[
        "loan_id", "product", "term", "orig_amount", "rate",
        "fico", "ltv", "dti", "origin_t", "payment", "util0",
    ]]
    monthly = panel[[
        "loan_id", "t", "month", "mob", "dpd", "state", "prev_state",
        "ead", "util", "remaining_term", "unemp", "hpi", "hpi_yoy", "stress",
    ]]
    macro_df = macro[["month", "t", "unemp", "hpi", "hpi_yoy", "stress"]]

    con = sqlite3.connect(db_path)
    loans.to_sql("loans", con, if_exists="replace", index=False)
    monthly.to_sql("monthly", con, if_exists="replace", index=False)
    defaults.to_sql("defaults", con, if_exists="replace", index=False)
    macro_df.to_sql("macro", con, if_exists="replace", index=False)
    con.close()

    n_rows = {t: _count(db_path, t) for t in ("loans", "monthly", "defaults", "macro")}
    print(f"已生成 {db_path}")
    for t, c in n_rows.items():
        print(f"  {t:<9} {c:>8,} 行")
    return db_path


def _count(db_path: str, table: str) -> int:
    con = sqlite3.connect(db_path)
    try:
        return int(con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    finally:
        con.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--loans", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    build(args.loans, args.seed)
