"""端到端运行：合成数据 → 特征 → PD 模型 → 模型验证 → 迁徙矩阵 → 前瞻性调整 → ECL 计量 → 报告。

用法：
    python run_pipeline.py --loans 4000 --cutoff 54
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from creditrisk.ecl import (
    DEFAULT_CFG,
    SCENARIOS,
    compute_portfolio_ecl,
    estimate_transition_matrix,
    fit_lgd_model,
    fit_stress_sensitivity,
    pd_term_structure,
    predict_lgd,
    scenario_comparison,
    scenario_matrix,
    summarise_by_stage,
)
from creditrisk.features import FEATURES, add_behavior_features, build_supervised_dataset, time_split
from creditrisk.metrics import auc_score, calibration_table, ks_score, psi
from creditrisk.models import LogisticIRLS
from creditrisk.simulate import macro_dataset, simulate_panel, static_attributes

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "reports"


def _fmt(df: pd.DataFrame, digits: int = 4) -> str:
    """手写 markdown 表格渲染，避免引入 tabulate 依赖。"""
    cols = list(df.columns)
    head = "| " + " | ".join(str(c) for c in cols) + " |"
    sep = "|" + "|".join(["---"] * len(cols)) + "|"
    body = []
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            if isinstance(v, (float, np.floating)):
                cells.append(f"{v:,.{digits}f}")
            elif isinstance(v, (int, np.integer)):
                cells.append(f"{v:,}")
            else:
                cells.append(str(v))
        body.append("| " + " | ".join(cells) + " |")
    return "\n".join([head, sep] + body)


def run(n_loans: int = 4000, cutoff_t: int = 54, seed: int = 42) -> None:
    REPORTS.mkdir(exist_ok=True)
    lines: list[str] = []
    log = lambda s: (print(s), lines.append(s))

    # ---------- 1. 数据 ----------
    macro = macro_dataset()
    attrs = static_attributes(n_loans=n_loans, seed=seed)
    panel, defaults = simulate_panel(attrs, macro, seed=seed)
    panel = add_behavior_features(panel)
    log(f"[1] 面板观测数 = {len(panel):,}，贷款笔数 = {attrs['loan_id'].nunique():,}，"
        f"累计违约 = {len(defaults):,}（{len(defaults)/len(attrs):.2%}）")

    # ---------- 2. PD 模型 ----------
    data = build_supervised_dataset(panel, defaults, horizon=12, min_mob=3)
    train, oot = time_split(data, cutoff_t)
    Xtr, ytr = train[FEATURES].to_numpy(float), train["y"].to_numpy(float)
    Xoo, yoo = oot[FEATURES].to_numpy(float), oot["y"].to_numpy(float)

    model = LogisticIRLS(l2=1e-4).fit(Xtr, ytr)
    p_tr, p_oo = model.predict_proba(Xtr), model.predict_proba(Xoo)
    log(f"\n[2] PD 模型（IRLS 逻辑回归，{model.n_iter_} 次迭代收敛，McFadden R²="
        f"{model.mcfadden_r2(Xtr, ytr):.3f}）")
    log(f"    训练集 AUC = {auc_score(ytr, p_tr):.4f} | KS = {ks_score(ytr, p_tr):.4f} | 违约率 = {ytr.mean():.2%}")
    log(f"    时间外 AUC = {auc_score(yoo, p_oo):.4f} | KS = {ks_score(yoo, p_oo):.4f} | 违约率 = {yoo.mean():.2%}")
    log(f"    分数 PSI（训练 vs 时间外）= {psi(p_tr, p_oo):.4f}")

    # ---------- 3. 迁徙率矩阵 ----------
    P, counts = estimate_transition_matrix(panel)
    beta = fit_stress_sensitivity(panel)
    log("\n[3] 月度迁徙率矩阵（行=期初状态，列=期末状态）")
    log(_fmt(P))
    log(f"    宏观压力敏感度 β = {beta:.4f}（压力指数每上升 1，向违约转移的对数几率上升 {beta:+.3f}）")

    # ---------- 4. 情景矩阵与 lifetime PD 曲线 ----------
    curves = {}
    for name, sc in SCENARIOS.items():
        Q = scenario_matrix(P, beta, sc["delta_stress"])
        curves[name] = pd_term_structure(Q, max_months=DEFAULT_CFG["max_horizon"])
    log("\n[4] 三情景前瞻性调整后、不同初始状态的 12 个月累计 PD：")
    rows = []
    for st in ["CURRENT", "DPD30", "DPD60"]:
        rows.append({
            "state": st,
            "pd12_base": curves["base"].iloc[12][st],
            "pd12_upside": curves["upside"].iloc[12][st],
            "pd12_downside": curves["downside"].iloc[12][st],
        })
    log(_fmt(pd.DataFrame(rows)))

    # ---------- 5. LGD 模型 ----------
    lgd_model = fit_lgd_model(defaults, attrs)
    lgd_all = predict_lgd(lgd_model, attrs)

    # ---------- 6. 报表时点 ECL ----------
    snap_t = int(panel["t"].max())
    snapshot = panel[panel["t"] == snap_t].copy()
    snapshot = snapshot.merge(defaults[["loan_id", "lgd"]], on="loan_id", how="left")
    lgd_snap = np.where(snapshot["lgd"].notna(), snapshot["lgd"].fillna(0.0), lgd_all[snapshot["loan_id"].to_numpy()])

    # 初始确认时的 PD（账龄最早一期） vs 报表时点的 PD —— 逐笔 SICR 相对判据的输入
    first_obs = data.sort_values(["loan_id", "t"]).groupby("loan_id").head(1)
    X_first, ids_first = first_obs[FEATURES].to_numpy(float), first_obs["loan_id"].astype(int).to_numpy()
    orig_pd = dict(zip(ids_first, model.predict_proba(X_first)))
    model_pd = dict(zip(snapshot["loan_id"].astype(int), model.predict_proba(snapshot[FEATURES].to_numpy(float))))

    ecl_df = compute_portfolio_ecl(snapshot, curves, lgd_snap, model_pd=model_pd, orig_pd=orig_pd)
    by_stage = summarise_by_stage(ecl_df)
    scen = scenario_comparison(ecl_df)

    log(f"\n[5] 报表时点 t={snap_t}，在贷 {len(ecl_df):,} 笔，风险敞口 ¥{ecl_df['ead'].sum():,.0f}")
    log("    阶段分布与拨备：")
    log(_fmt(by_stage))
    log("\n    情景加权：")
    log(_fmt(scen))
    log(f"\n    组合拨备合计 = ¥{ecl_df['ecl'].sum():,.0f}"
        f"（覆盖率 {ecl_df['ecl'].sum()/ecl_df['ead'].sum():.2%}，含管理层叠加 {DEFAULT_CFG['management_overlay']:.0%}）")

    # ---------- 7. 落盘 ----------
    md = "\n".join(lines)
    (REPORTS / "ecl_report.md").write_text(
        "# IFRS 9 预期信用损失计量报告（合成数据演示）\n\n" + md + "\n", encoding="utf-8")
    ecl_df.to_csv(REPORTS / "ecl_by_exposure.csv", index=False, encoding="utf-8-sig")
    P.to_csv(REPORTS / "transition_matrix.csv", encoding="utf-8-sig")
    model.summary(FEATURES).to_csv(REPORTS / "pd_coefficients.csv", index=False, encoding="utf-8-sig")
    calibration_table(yoo, p_oo).to_csv(REPORTS / "calibration_oot.csv", index=False, encoding="utf-8-sig")
    print(f"\n报告已写入 {REPORTS / 'ecl_report.md'}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--loans", type=int, default=4000)
    ap.add_argument("--cutoff", type=int, default=54, help="OOT 切分月序号（54 = 2022-06）")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    run(n_loans=a.loans, cutoff_t=a.cutoff, seed=a.seed)


if __name__ == "__main__":
    main()
