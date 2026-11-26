"""特征工程 + 标签定义 + 时间外（OOT）切分。

行内约定：所有行为特征只允许使用"截至观察点已发生"的信息，
任何用未来信息构造的特征都会让 AUC 虚高，这是模型验证环节最容易被打回的一点。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

STATE_ORDER = ["CURRENT", "DPD30", "DPD60", "DEFAULT"]

FEATURES = [
    "util",
    "max_dpd_6m",
    "delinq_cnt_12m",
    "util_trend",
    "bal_ratio",
    "mob",
    "fico",
    "ltv",
    "dti",
    "unemp",
    "hpi_yoy",
]


def map_state(dpd: pd.Series) -> np.ndarray:
    """按监管口径把逾期天数映射成四个状态（30/60/90 天为分界）。"""
    d = pd.to_numeric(dpd, errors="coerce").fillna(0.0)
    return np.select([d >= 90, d >= 60, d >= 30], ["DEFAULT", "DPD60", "DPD30"], default="CURRENT")


def add_behavior_features(panel: pd.DataFrame) -> pd.DataFrame:
    """构造行为评分特征 + 上期状态（用于估计迁徙率矩阵）。"""
    df = panel.sort_values(["loan_id", "t"]).copy()
    g = df.groupby("loan_id", sort=False)

    df["state"] = map_state(df["dpd"])
    df["prev_dpd"] = g["dpd"].shift(1)
    df["prev_state"] = map_state(df["prev_dpd"])

    df["next_t"] = g["t"].shift(-1)
    df["next_state"] = g["state"].shift(-1)
    df["next_ok"] = (df["next_t"] - df["t"]) == 1

    df["max_dpd_6m"] = g["dpd"].transform(lambda s: s.shift(1).rolling(6, min_periods=1).max()).fillna(0.0)
    delinq = (df["dpd"] > 0).astype(float)
    df["delinq_cnt_12m"] = delinq.groupby(df["loan_id"]).transform(
        lambda s: s.shift(1).rolling(12, min_periods=1).sum()
    ).fillna(0.0)
    util_past = g["util"].transform(lambda s: s.shift(1).rolling(6, min_periods=1).mean())
    util_long = g["util"].transform(lambda s: s.shift(1).rolling(12, min_periods=1).mean())
    df["util_mean_6m"] = util_past.fillna(df["util"])
    df["util_trend"] = (df["util"] - util_long).fillna(0.0)
    df["bal_ratio"] = df["ead"] / df["orig_amount"].replace(0, np.nan)
    df["bal_ratio"] = df["bal_ratio"].fillna(1.0)
    return df


def build_supervised_dataset(panel: pd.DataFrame, defaults: pd.DataFrame, horizon: int = 12, min_mob: int = 3) -> pd.DataFrame:
    """构造 12 个月违约预测标签。

    关键点：
    - 只保留"观察窗口足够长"的样本，避免右删失把坏客户误标成好客户；
    - 违约当月及之后的观测不进入样本（否则标签泄露）。
    """
    df = panel.copy()
    dm = defaults.set_index("loan_id")["default_t"]
    df["default_t"] = df["loan_id"].map(dm)
    last_t = df.groupby("loan_id")["t"].transform("max")

    hit = df["default_t"].notna() & (df["default_t"] > df["t"]) & (df["default_t"] <= df["t"] + horizon)
    df["y"] = hit.astype(int)

    observable = (df["t"] + horizon <= last_t) | (df["y"] == 1)
    before_default = df["default_t"].isna() | (df["t"] < df["default_t"])
    out = df[(df["mob"] >= min_mob) & observable & before_default].copy()
    return out


def time_split(df: pd.DataFrame, cutoff_t: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """按时间切分训练集 / 时间外验证集（OOT）。信用评级模型严禁随机切分。"""
    train = df[df["t"] <= cutoff_t].copy()
    oot = df[df["t"] > cutoff_t].copy()
    return train, oot
