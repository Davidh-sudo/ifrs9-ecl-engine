"""IFRS 9 / CAS 22 预期信用损失（ECL）引擎核心。

计量链路严格按照《商业银行预期信用损失法实施管理办法》（银保监规〔2022〕10 号）的框架：
    风险分组 → 阶段划分(SICR) → 模型搭建(PD/LGD/EAD) → 前瞻性调整(FLI) → 管理层叠加(MA) → 参数管理/模型验证

其中 ECL = Σ(t=1..T) EAD_t × PD_marginal_t × LGD × DF_t，再按情景概率加权。
- 阶段一：未来 12 个月 ECL
- 阶段二、三：整个存续期 ECL
- 违约 90 天以上 / 逾期超 30 天至少划入阶段二 —— 监管的硬性下限
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .features import STATE_ORDER
from .models import LogisticIRLS, OLSRegression, sigmoid

SCENARIOS = {
    "base": {"weight": 0.50, "delta_stress": 0.00, "lgd_mult": 1.00},
    "upside": {"weight": 0.25, "delta_stress": -0.30, "lgd_mult": 0.92},
    "downside": {"weight": 0.25, "delta_stress": 0.45, "lgd_mult": 1.15},
}

DEFAULT_CFG = {
    "sicr_relative": 2.0,      # 相对判据：当前 lifetime PD / 初始 lifetime PD ≥ 2 倍
    "sicr_absolute": 0.002,    # 绝对判据：lifetime PD 绝对增量门槛
    "recovery_lag_months": 12, # 违约资产回收周期假设
    "prepay_rate": 0.008,      # 年提前还款（用于 EAD 投射）
    "management_overlay": 0.05,# 管理层叠加：组合层面额外计提比例
    "max_horizon": 480,
}


# --------------------------------------------------------------------------- #
# 1. 迁徙率矩阵（Markov / roll-rate）
# --------------------------------------------------------------------------- #
def estimate_transition_matrix(panel: pd.DataFrame):
    """月度状态转移概率矩阵 + 原始计数矩阵。

    状态：CURRENT(正常) → DPD30 → DPD60 → DEFAULT(违约，吸收态)
    """
    pairs = panel[panel["next_ok"]]
    counts = pd.crosstab(pairs["state"], pairs["next_state"])
    counts = counts.reindex(index=STATE_ORDER, columns=STATE_ORDER).fillna(0.0)

    # 违约是吸收态：月末即违约且无下一条观测的样本，记为 DEFAULT → DEFAULT
    terminal_default = int(((panel["state"] == "DEFAULT") & (~panel["next_ok"])).sum())
    counts.loc["DEFAULT", "DEFAULT"] += terminal_default

    row_tot = counts.sum(axis=1).replace(0, np.nan)
    P = counts.div(row_tot, axis=0).fillna(0.0)
    P.loc["DEFAULT", :] = 0.0
    P.loc["DEFAULT", "DEFAULT"] = 1.0
    return P, counts


def fit_stress_sensitivity(panel: pd.DataFrame) -> float:
    """估计"下月违约概率"对宏观压力指数的敏感度 β（含 FE？此处为简化版 pooled 估计）。

    β 就是后面做前瞻性调整(FLI)的系数：压力指数上升 Δ → 违约对数几率上升 β·Δ。
    """
    d = panel[(panel["next_ok"]) & (panel["state"] != "DEFAULT")]
    X = d[["stress"]].to_numpy(dtype=float)
    y = (d["next_state"] == "DEFAULT").astype(int).to_numpy(dtype=float)
    lr = LogisticIRLS(l2=1e-4).fit(X, y)
    return float(lr.coef_[0])


def scenario_matrix(P: pd.DataFrame, beta: float, delta_stress: float) -> pd.DataFrame:
    """把基准矩阵按情景做前瞻性调整：改变向 DEFAULT 的转移概率，非违约流向同比例缩放。"""
    Q = P.copy().astype(float)
    non_default = STATE_ORDER[:-1]
    for s in non_default:
        p0 = float(np.clip(P.loc[s, "DEFAULT"], 1e-9, 1 - 1e-9))
        p1 = float(sigmoid(np.log(p0 / (1.0 - p0)) + beta * delta_stress))
        p1 = float(np.clip(p1, 1e-9, 1 - 1e-6))
        rest = Q.loc[s, non_default].to_numpy(dtype=float)
        tot = float(rest.sum())
        if tot <= 1e-12:
            Q.loc[s, :] = 0.0
            Q.loc[s, "DEFAULT"] = 1.0
            continue
        for j, col in enumerate(non_default):
            Q.loc[s, col] = rest[j] * ((1.0 - p1) / tot)
        Q.loc[s, "DEFAULT"] = p1
    Q.loc["DEFAULT", :] = 0.0
    Q.loc["DEFAULT", "DEFAULT"] = 1.0
    return Q


def pd_term_structure(Q: pd.DataFrame, max_months: int = 480) -> pd.DataFrame:
    """累计违约概率曲线：Q^t 作用于 DEFAULT 吸收向量，得到 t 个月内违约的累计 PD。"""
    Qm = Q.to_numpy(dtype=float)
    idx = STATE_ORDER.index("DEFAULT")
    u = np.zeros(len(STATE_ORDER))
    u[idx] = 1.0
    cum = np.zeros((max_months + 1, len(STATE_ORDER)))
    cum[0] = u
    for t in range(1, max_months + 1):
        u = Qm @ u
        cum[t] = u
    out = pd.DataFrame(cum, columns=STATE_ORDER)
    out.index.name = "months"
    return out


# --------------------------------------------------------------------------- #
# 2. EAD 投射
# --------------------------------------------------------------------------- #
def ead_schedule(ead0: float, annual_rate: float, payment: float, months: int,
                 revolver: bool = False, prepay: float = 0.008) -> np.ndarray:
    """未来每期的预期风险敞口：等额本息摊还 × 提前还款生存率。"""
    r = annual_rate / 12.0
    bal = float(ead0)
    surv = 1.0
    out = np.zeros(months)
    for m in range(1, months + 1):
        surv *= (1.0 - prepay / 12.0)
        if not revolver:
            bal = max(bal * (1.0 + r) - payment, 0.0)
        out[m - 1] = bal * surv
    return out


# --------------------------------------------------------------------------- #
# 3. LGD 模型
# --------------------------------------------------------------------------- #
def _lgd_design(df: pd.DataFrame) -> np.ndarray:
    return np.column_stack([
        df["ltv"].to_numpy(dtype=float),
        (df["product"] == "consumer").astype(float).to_numpy(),
        (df["product"] == "credit_card").astype(float).to_numpy(),
        ((700.0 - df["fico"].to_numpy(dtype=float)) / 60.0),
    ])


def fit_lgd_model(defaults: pd.DataFrame, attrs: pd.DataFrame) -> OLSRegression:
    d = defaults.merge(attrs, on="loan_id", how="left")
    return OLSRegression().fit(_lgd_design(d), d["lgd"].to_numpy(dtype=float))


def predict_lgd(model: OLSRegression, df: pd.DataFrame) -> np.ndarray:
    return np.clip(model.predict(_lgd_design(df)), 0.05, 0.95)


# --------------------------------------------------------------------------- #
# 4. 阶段划分（SICR）
# --------------------------------------------------------------------------- #
def assign_stage(dpd: float, state: str, pd_now: float | None, pd_orig: float | None, cfg: dict) -> int:
    """三阶段划分：监管硬性下限 + 逐笔 PD 的相对/绝对 SICR 判据。

    注意：SICR 判据必须"同口径"对比 —— 用当前 12 个月 PD 对比该笔贷款初始时的 12 个月 PD。
    若拿"剩余存续期 PD"去除以"初始 12 个月 PD"，则任何长期限贷款都会被误划入阶段二。
    """
    if state == "DEFAULT" or dpd >= 90:
        return 3
    if dpd >= 30:
        return 2
    if pd_now is None or not pd_orig or pd_orig <= 0:
        return 1
    relative_ok = pd_now >= cfg["sicr_relative"] * pd_orig
    absolute_ok = (pd_now - pd_orig) >= cfg["sicr_absolute"]
    return 2 if (relative_ok and absolute_ok) else 1


# --------------------------------------------------------------------------- #
# 5. 组合层面 ECL
# --------------------------------------------------------------------------- #
def compute_portfolio_ecl(snapshot: pd.DataFrame, curves: dict[str, pd.DataFrame],
                          lgd: np.ndarray, cfg: dict | None = None,
                          model_pd: dict[int, float] | None = None,
                          orig_pd: dict[int, float] | None = None) -> pd.DataFrame:
    """对快照时点的每一笔敞口计算 ECL。snapshot 每笔贷款一行。"""
    cfg = {**DEFAULT_CFG, **(cfg or {})}
    snap = snapshot.reset_index(drop=True)
    lgd = np.asarray(lgd, dtype=float)
    cur_idx = {s: STATE_ORDER.index(s) for s in STATE_ORDER}

    records = []
    for i, row in enumerate(snap.itertuples(index=False)):
        state = row.state if row.state in STATE_ORDER else "CURRENT"

        horizon = int(min(max(row.remaining_term, 1), cfg["max_horizon"])) if row.remaining_term > 0 else 12
        horizon_1y = 12
        lid = int(row.loan_id)
        pd_now = model_pd.get(lid) if model_pd else None
        pd_orig = orig_pd.get(lid) if orig_pd else None
        stage = assign_stage(float(row.dpd), state, pd_now, pd_orig, cfg)

        months = horizon_1y if stage == 1 else (cfg["recovery_lag_months"] if stage == 3 else horizon)
        revolver = (row.product == "credit_card")
        sched = ead_schedule(row.ead, row.rate, row.payment, months,
                             revolver=revolver, prepay=cfg["prepay_rate"])

        ecl_by_scen = {}
        for name, sc in SCENARIOS.items():
            lgd_i = float(np.clip(lgd[i] * sc["lgd_mult"], 0.05, 0.95))
            if stage == 3:
                # 违约资产：按回收周期折现后的 LGD 敞口
                df_t = (1.0 + row.rate) ** (-cfg["recovery_lag_months"] / 12.0)
                ecl_by_scen[name] = lgd_i * float(row.ead) * df_t
            else:
                cum = curves[name].iloc[: months + 1, cur_idx[state]].to_numpy(dtype=float)
                marginal = np.maximum(np.diff(cum), 0.0)
                df_ts = (1.0 + row.rate) ** (-np.arange(1, months + 1) / 12.0)
                ecl_by_scen[name] = float(np.sum(sched * marginal * lgd_i * df_ts))

        ecl_w = sum(SCENARIOS[k]["weight"] * ecl_by_scen[k] for k in SCENARIOS)
        records.append(
            {
                "loan_id": int(row.loan_id),
                "product": row.product,
                "state": state,
                "stage": stage,
                "ead": float(row.ead),
                "pd_12m_model": pd_now if pd_now is not None else np.nan,
                "pd_12m_orig": pd_orig if pd_orig is not None else np.nan,
                "lgd": float(lgd[i]),
                "ecl_base": ecl_by_scen["base"],
                "ecl_upside": ecl_by_scen["upside"],
                "ecl_downside": ecl_by_scen["downside"],
                "ecl": ecl_w * (1.0 + cfg["management_overlay"]),
            }
        )
    return pd.DataFrame.from_records(records)


def summarise_by_stage(ecl_df: pd.DataFrame) -> pd.DataFrame:
    out = ecl_df.groupby("stage").agg(
        n=("loan_id", "size"),
        exposure=("ead", "sum"),
        ecl=("ecl", "sum"),
        ecl_base=("ecl_base", "sum"),
        ecl_downside=("ecl_downside", "sum"),
    ).reset_index()
    out["share_of_exposure"] = out["exposure"] / out["exposure"].sum()
    out["coverage_ratio"] = out["ecl"] / out["exposure"]
    return out


def scenario_comparison(ecl_df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for name, sc in SCENARIOS.items():
        col = f"ecl_{name}"
        rows.append({"scenario": name, "weight": sc["weight"], "ecl": ecl_df[col].sum(),
                     "coverage_ratio": ecl_df[col].sum() / ecl_df["ead"].sum()})
    return pd.DataFrame(rows)
