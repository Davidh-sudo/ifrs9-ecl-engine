"""纯 numpy/pandas 实现的评估指标（不依赖 sklearn）。

面试官常问："AUC 和 KS 分别是怎么算的？" —— 能手写出来比调包更有说服力。
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def auc_score(y, score) -> float:
    """ROC 曲线下面积。等价于 Wilcoxon 秩和检验统计量。"""
    y = np.asarray(y, dtype=float)
    s = np.asarray(score, dtype=float)
    n1 = float(y.sum())
    n0 = float(len(y) - n1)
    if n1 == 0 or n0 == 0:
        return float("nan")
    ranks = pd.Series(s).rank(method="average").to_numpy()
    return float((ranks[y == 1].sum() - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def ks_score(y, score) -> float:
    """KS = 好坏客户累计分布函数的最大垂直距离。"""
    y = np.asarray(y, dtype=float)
    s = np.asarray(score, dtype=float)
    order = np.argsort(s)
    y = y[order]
    n1 = float(y.sum())
    n0 = float(len(y) - n1)
    if n1 == 0 or n0 == 0:
        return float("nan")
    cdf_bad = np.cumsum(y) / n1
    cdf_good = np.cumsum(1.0 - y) / n0
    return float(np.max(np.abs(cdf_bad - cdf_good)))


def psi(expected, actual, bins: int = 10) -> float:
    """群体稳定性指数 PSI。<0.10 稳定，0.10~0.25 需关注，>0.25 显著偏移。"""
    e = np.asarray(expected, dtype=float)
    a = np.asarray(actual, dtype=float)
    cuts = np.unique(np.percentile(e, np.linspace(0, 100, bins + 1)))
    if len(cuts) < 3:
        return 0.0
    e_pct = np.histogram(e, bins=cuts)[0] / len(e)
    a_pct = np.histogram(a, bins=cuts)[0] / len(a)
    eps = 1e-6
    e_pct = np.clip(e_pct, eps, None)
    a_pct = np.clip(a_pct, eps, None)
    return float(np.sum((a_pct - e_pct) * np.log(a_pct / e_pct)))


def calibration_table(y, score, bins: int = 10) -> pd.DataFrame:
    """十分位校准表：看预测 PD 与实际违约率是否站得住（Basel 要求 PD 校准准确）。"""
    df = pd.DataFrame({"y": np.asarray(y), "pd": np.asarray(score)})
    df["bucket"] = pd.qcut(df["pd"].rank(method="first"), bins, labels=False)
    out = df.groupby("bucket").agg(n=("y", "size"), mean_pd=("pd", "mean"), actual=("y", "mean")).reset_index()
    out["ratio"] = (out["actual"] / out["mean_pd"]).replace([np.inf, -np.inf], np.nan)
    return out
