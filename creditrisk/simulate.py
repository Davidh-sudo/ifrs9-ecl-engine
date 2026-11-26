"""合成一份零售/小微信贷组合的月度面板数据。

为什么要合成数据：
1. 真实信贷数据（LendingClub / Freddie Mac / 行内样本）要么要注册、要么受保密限制，
   但它不影响你把整套 ECL 管线先跑通；
2. 合成数据自带完整的逾期演变路径（正常 → 逾期30 → 逾期60 → 违约），
   因此可以直接估计迁徙率矩阵，这正是 IFRS 9 三阶段划分与 lifetime PD 的地基；
3. 面试时说明"数据为合成 + 提供真实数据适配接口"，反而显得你懂行内的合规红线。

替换真实数据：把 `static_attributes` / `simulate_panel` 换成读取你的 CSV 即可，
只要输出同样的列：loan_id, t(月序号), mob, dpd, ead, util, remaining_term + 静态属性表。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

START, END = "2018-01", "2023-12"
MONTHS = pd.period_range(START, END, freq="M")


def macro_dataset(seed: int = 0) -> pd.DataFrame:
    """宏观时间序列：失业率 + 房价指数。含 2020 年中的一次下行冲击。

    stress：把宏观变量压成一个标量"信用压力指数"，后面做前瞻性调整(FLI)时用。
    """
    t = np.arange(len(MONTHS))
    unemp = 4.8 + 0.30 * np.sin(t / 11.0) + 2.4 * np.exp(-((t - 30) ** 2) / 10.0)
    hpi = 100.0 * np.exp(0.0022 * t) - 8.0 * np.exp(-((t - 33) ** 2) / 26.0)
    df = pd.DataFrame({"month": MONTHS.astype(str), "t": t, "unemp": unemp, "hpi": hpi})
    df["hpi_yoy"] = df["hpi"].pct_change(12).fillna(0) * 100.0
    yoy_mean = float(df.loc[12:, "hpi_yoy"].mean())
    df["hpi_yoy"] = df["hpi_yoy"].where(df.index >= 12, yoy_mean)
    df["stress"] = 0.30 * (df["unemp"] - 4.8) - 0.010 * (df["hpi_yoy"] - yoy_mean)
    return df


def annuity_payment(balance: np.ndarray, annual_rate: np.ndarray, n_months: np.ndarray) -> np.ndarray:
    """等额本息月供。n<=0 时返回月息（循环额度用）。"""
    r = annual_rate / 12.0
    out = np.where(n_months > 0, balance * r / (1.0 - np.power(1.0 + r, -n_months)), balance * r)
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)


def static_attributes(n_loans: int = 4000, seed: int = 7) -> pd.DataFrame:
    """贷款层面的静态属性（起租时的信息）。"""
    rng = np.random.default_rng(seed)
    product = rng.choice(["mortgage", "consumer", "credit_card"], size=n_loans, p=[0.30, 0.40, 0.30])
    term = np.zeros(n_loans, dtype=int)
    amount = np.zeros(n_loans)
    for p in ("mortgage", "consumer", "credit_card"):
        m = product == p
        if p == "mortgage":
            term[m] = rng.choice([120, 180, 240], size=m.sum())
            amount[m] = np.exp(rng.normal(np.log(600_000), 0.45, size=m.sum()))
        elif p == "consumer":
            term[m] = rng.choice([12, 24, 36, 48], size=m.sum())
            amount[m] = np.exp(rng.normal(np.log(45_000), 0.55, size=m.sum()))
        else:
            term[m] = 60  # 循环额度按 60 个月做敞口投射
            amount[m] = np.exp(rng.normal(np.log(30_000), 0.60, size=m.sum()))

    fico = np.clip(rng.normal(690, 65, n_loans), 520, 850)
    ltv = np.clip(rng.beta(2.2, 2.0, n_loans) * 1.35, 0.15, 1.25)
    dti = np.clip(rng.gamma(3.0, 0.12, n_loans), 0.05, 0.95)
    rate = np.where(product == "credit_card", 0.18, np.where(product == "consumer", 0.11, 0.055))
    rate = rate * (1 + (700 - fico) / 700 * 0.55)

    df = pd.DataFrame(
        {
            "loan_id": np.arange(n_loans),
            "product": product,
            "term": term,
            "orig_amount": np.round(amount, 2),
            "rate": np.round(rate, 4),
            "fico": np.round(fico).astype(int),
            "ltv": np.round(ltv, 3),
            "dti": np.round(dti, 3),
            "origin_t": rng.integers(0, 36, size=n_loans),  # 放款发生在前 36 个月内
        }
    )
    df["payment"] = np.round(annuity_payment(df["orig_amount"].to_numpy(), df["rate"].to_numpy(), df["term"].to_numpy()), 2)
    df["util0"] = np.clip(rng.beta(2, 3, n_loans) + 0.15, 0.05, 1.0)
    return df


def simulate_panel(attrs: pd.DataFrame, macro: pd.DataFrame, seed: int = 42, recovery_stay: int = 12,
                   base_intercept: float = -5.80):
    """月度逐笔账龄推进，返回 (panel, defaults, static)。

    贷款发生提前结清/到期后退出；发生违约后保留 recovery_stay 个月作为回收期（对应 IFRS 9 阶段三），
    这样在报表时点才能看到真实的阶段三敞口。
    """
    rng = np.random.default_rng(seed)
    n = len(attrs)
    L = len(MONTHS)

    origin = attrs["origin_t"].to_numpy()
    term = attrs["term"].to_numpy()
    mrate = attrs["rate"].to_numpy() / 12.0
    pmt = attrs["payment"].to_numpy()
    ltv = attrs["ltv"].to_numpy()
    revolver = (attrs["product"] == "credit_card").to_numpy()

    z_fico = -(attrs["fico"].to_numpy() - 700) / 60.0
    z_ltv = (ltv - 0.65) / 0.20
    z_dti = (attrs["dti"].to_numpy() - 0.35) / 0.15
    stress = macro["stress"].to_numpy()

    bal = attrs["orig_amount"].to_numpy().astype(float).copy()
    util = attrs["util0"].to_numpy().astype(float).copy()
    dpd = np.zeros(n)
    mob = np.zeros(n, dtype=int)
    alive = np.zeros(n, dtype=bool)
    exited = np.zeros(n, dtype=bool)
    is_def = np.full(n, -1, dtype=int)

    rows, defaults = [], []
    for t in range(L):
        alive = alive | (origin == t)
        act = alive & ~exited
        if not act.any():
            continue
        i = np.where(act)[0]
        on_track = is_def[i] >= 0  # 已进入违约状态、处于回收期的资产

        new_dpd = dpd[i].copy()
        default_now = np.zeros(i.size, dtype=bool)
        paid = np.zeros(i.size, dtype=bool)

        nd = ~on_track
        if nd.any():
            j = i[nd]
            was_del = dpd[j] > 0
            x = (
                base_intercept
                + 0.42 * z_fico[j]
                + 0.30 * z_ltv[j]
                + 0.22 * z_dti[j]
                + 0.55 * np.clip(util[j], 0, 1)
                + 1.35 * stress[t]
                + 0.30 * (mob[j] < 12)
                + 1.60 * was_del  # 逾期惯性：已经逾期的账户再次逾期的概率显著更高
            )
            miss = rng.random(j.size) < 1.0 / (1.0 + np.exp(-x))
            cured = was_del & ~miss & (rng.random(j.size) < 0.45)
            cont = was_del & ~miss & ~cured
            # 账龄演变：回补(cure)→回到正常；再次未还款→在当前 dpd 上加深（不可回退）
            step = np.where(miss | cont, 30.0 + 30.0 * (rng.random(j.size) < 0.10), 0.0)
            d_keep = np.where(was_del, dpd[j] + step, np.where(miss, 30.0, dpd[j]))
            d_new = np.where(cured, 0.0, d_keep)
            skip_default = miss & (rng.random(j.size) < 0.015)  # 突发事件直接违约
            d_new = np.where(skip_default, 90.0, d_new)
            dflt = d_new >= 90.0
            new_dpd[nd] = np.where(dflt, 90.0, d_new)
            default_now[nd] = dflt
            paid[nd] = (new_dpd[nd] == 0) & ~dflt
            util_step = rng.normal(0.0, 0.035, j.size) + np.where(miss, 0.06, -0.012)
            util[j] = np.clip(util[j] + util_step, 0.02, 1.0)

        if on_track.any():
            new_dpd[on_track] = 90.0
        dpd[i] = new_dpd

        grown = bal[i] * (1.0 + mrate[i])
        amort = np.maximum(grown - pmt[i], 0.0)
        bal[i] = np.where(paid, amort, np.where(on_track, bal[i], grown))
        drawn = revolver[i] & paid & (rng.random(i.size) < 0.35)
        bal[i] = np.where(drawn, bal[i] * (1.0 + 0.12 * util[i]), bal[i])
        mob[i] = mob[i] + 1

        rows.append(
            pd.DataFrame(
                {
                    "loan_id": i,
                    "t": t,
                    "mob": mob[i],
                    "dpd": dpd[i],
                    "ead": np.round(bal[i], 2),
                    "util": np.round(util[i], 4),
                    "remaining_term": np.maximum(term[i] - mob[i], 0),
                }
            )
        )

        if default_now.any():
            di = i[default_now]
            lgd = np.clip(0.16 + 0.55 * np.maximum(ltv[di] - 0.5, 0) / 0.5 + rng.normal(0, 0.10, di.size), 0.05, 0.95)
            defaults.append(
                pd.DataFrame({"loan_id": di, "default_t": t, "ead_at_default": np.round(bal[di], 2), "lgd": np.round(lgd, 4)})
            )
            is_def[di] = t

        prepay = (~on_track) & paid & (rng.random(i.size) < 0.008)
        mature = (~on_track) & (mob[i] >= term[i]) & ~revolver[i]
        recovered = on_track & ((t - is_def[i]) >= recovery_stay)
        exited[i[prepay | mature | recovered]] = True

    panel = pd.concat(rows, ignore_index=True)
    panel = panel.merge(macro[["t", "month", "unemp", "hpi", "hpi_yoy", "stress"]], on="t", how="left")
    panel = panel.merge(attrs, on="loan_id", how="left")
    panel = panel.sort_values(["loan_id", "t"]).reset_index(drop=True)

    defaults = pd.concat(defaults, ignore_index=True) if defaults else pd.DataFrame(columns=["loan_id", "default_t", "ead_at_default", "lgd"])
    return panel, defaults
