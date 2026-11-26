"""PD 模型：手写的 IRLS 逻辑回归 + OLS（线性回归）。

为什么不用 sklearn：
- 行内 OD上调性强即可解释”——评分卡本质是逻辑回归，面试常要求推导 Newton-Raphson / IRLS 迭代；
- 手写实现顺手就能拿到系数的标准误、z 值、显著性和优势比，这是建模报告里的标配。
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def sigmoid(z: np.ndarray) -> np.ndarray:
    z = np.clip(z, -35.0, 35.0)
    return 1.0 / (1.0 + np.exp(-z))


class LogisticIRLS:
    """带 L2 惩罚的逻辑回归（IRLS / Fisher scoring 迭代）。"""

    def __init__(self, l2: float = 1e-6, max_iter: int = 80, tol: float = 1e-9):
        self.l2 = l2
        self.max_iter = max_iter
        self.tol = tol

    def _std(self, X: np.ndarray) -> np.ndarray:
        return (X - self.mu_) / self.sd_

    def fit(self, X, y) -> "LogisticIRLS":
        Xa = np.asarray(X, dtype=float)
        ya = np.asarray(y, dtype=float)
        self.mu_ = Xa.mean(axis=0)
        sd = Xa.std(axis=0)
        self.sd_ = np.where(sd > 0, sd, 1.0)
        Xs = self._std(Xa)
        n, k = Xs.shape
        Xd = np.column_stack([np.ones(n), Xs])

        beta = np.zeros(k + 1)
        pen = np.full(k + 1, self.l2)
        pen[0] = 0.0  # 截距不惩罚
        self.n_iter_ = 0
        XtWX_inv = None
        for it in range(self.max_iter):
            eta = Xd @ beta
            mu = sigmoid(eta)
            w = np.clip(mu * (1.0 - mu), 1e-8, None)
            z = eta + (ya - mu) / w
            Xtw = Xd.T * w
            H = Xtw @ Xd + np.diag(pen)
            grad = Xd.T @ (ya - mu) - pen * beta
            step = np.linalg.solve(H, grad)
            beta_new = beta + step
            if np.max(np.abs(beta_new - beta)) < self.tol:
                beta = beta_new
                XtWX_inv = np.linalg.pinv(H)
                self.n_iter_ = it + 1
                break
            beta = beta_new
            XtWX_inv = np.linalg.pinv(H)
            self.n_iter_ = it + 1

        self.beta_std_ = beta
        self.cov_ = XtWX_inv
        # 还原到原始量纲的系数
        self.intercept_ = beta[0] - np.sum(beta[1:] * self.mu_ / self.sd_)
        self.coef_ = beta[1:] / self.sd_
        return self

    def predict_proba(self, X) -> np.ndarray:
        Xs = self._std(np.asarray(X, dtype=float))
        Xd = np.column_stack([np.ones(len(Xs)), Xs])
        return sigmoid(Xd @ self.beta_std_)

    def mcfadden_r2(self, X, y) -> float:
        p = np.clip(self.predict_proba(X), 1e-9, 1 - 1e-9)
        ya = np.asarray(y, dtype=float)
        ll = np.sum(ya * np.log(p) + (1 - ya) * np.log(1 - p))
        p0 = np.clip(np.mean(ya), 1e-9, 1 - 1e-9)
        ll0 = np.sum(ya * np.log(p0) + (1 - ya) * np.log(1 - p0))
        return float(1.0 - ll / ll0)

    def summary(self, feature_names) -> pd.DataFrame:
        """回归结果表：标准化系数 / 标准误 / z 值 / 优势比。"""
        beta = self.beta_std_
        se = np.sqrt(np.clip(np.diag(self.cov_), 0, None))
        names = ["intercept"] + list(feature_names)
        raw = np.r_[self.intercept_, self.coef_]
        return pd.DataFrame(
            {
                "feature": names,
                "coef_standardized": beta,
                "std_err": se,
                "z_value": beta / np.where(se > 0, se, np.nan),
                "coef_raw": raw,
                "odds_ratio": np.exp(beta),
            }
        )


class OLSRegression:
    """最小二乘线性回归（用于 LGD 模型）。"""

    def __init__(self):
        self.coef_ = None

    def fit(self, X, y) -> "OLSRegression":
        Xa = np.column_stack([np.ones(len(X)), np.asarray(X, dtype=float)])
        ya = np.asarray(y, dtype=float)
        self.coef_, *_ = np.linalg.lstsq(Xa, ya, rcond=None)
        self.columns_ = None
        return self

    def predict(self, X) -> np.ndarray:
        Xa = np.column_stack([np.ones(len(X)), np.asarray(X, dtype=float)])
        return np.clip(Xa @ self.coef_, 0.0, 1.0)
