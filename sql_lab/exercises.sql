-- ============================================================
--  SQL 练习 · 风控取数三板斧（对应 IFRS 9 ECL 项目数据）
--  用 sql_lab/creditrisk.db 作答，四张表：
--    loans     贷款静态属性（每笔贷款一行）
--    monthly   逐月账龄面板（每笔贷款每月一行，含状态 state / prev_state）
--    defaults  违约事件表（每笔违约一行，含 LGD）
--    macro     宏观序列（失业率 / 房价）
--
--  建议：先自己写，卡住了再看 solutions.sql。
--  每题只考一个核心语法点，由易到难。
-- ============================================================

-- 数据字典速查（写题时对照）
-- loans:    loan_id, product, term, orig_amount, rate, fico, ltv, dti, origin_t, payment, util0
-- monthly:  loan_id, t, month, mob, dpd, state, prev_state, ead, util, remaining_term, unemp, hpi, hpi_yoy, stress
-- defaults: loan_id, default_t, ead_at_default, lgd
-- macro:    month, t, unemp, hpi, hpi_yoy, stress
-- state 取值: CURRENT / DPD30 / DPD60 / DEFAULT（逾期 30/60/90 天分界）

-- ===================== Level 1 · 取数与聚合 =====================
-- Q1. 查看 loans 表里前 10 笔贷款的 loan_id、product、fico、orig_amount。
--     (SELECT / LIMIT)

-- Q2. loans 表一共有多少笔贷款？平均 FICO 分是多少？
--     (COUNT / AVG)

-- Q3. 按产品(product)分组，统计每类产品的贷款笔数和平均放款金额(orig_amount)，
--     结果按笔数降序排列。(GROUP BY / ORDER BY)

-- Q4. FICO 低于 600 分的贷款有多少笔？它们的平均 DTI(dti) 是多少？
--     (WHERE + 聚合)

-- Q5. 找出放款金额(orig_amount)最高的 5 笔贷款，显示 loan_id、product、orig_amount、fico。
--     (ORDER BY + LIMIT)

-- ===================== Level 2 · 多表关联 JOIN =====================
-- Q6. 关联 monthly 和 loans：统计每个产品在「最近一个观察月」(t 最大) 的逾期率
--     （dpd>=30 的账户占该产品当月账户数的比例）。用子查询找 max(t)。
--     (JOIN + 子查询 + CASE WHEN)

-- Q7. 关联 defaults 和 loans：按产品统计违约笔数和平均 LGD。
--     (JOIN + GROUP BY)

-- Q8. 找出「放款后 12 个月内就违约」的贷款（default_t - origin_t <= 12），
--     统计笔数，以及它占全部贷款(loans 总行数)的百分比。
--     (JOIN + 标量子查询算分母)

-- Q9. 信用卡(credit_card)产品中，历史 util 曾超过 0.8 的账户，它们的平均 FICO 是多少？
--     (IN 子查询)

-- ===================== Level 3 · 窗口函数 =====================
-- Q10. 找出每笔贷款「首次进入逾期(dpd>=30)」的时间点 t。
--      提示：先筛出 dpd>=30 的行，再用 ROW_NUMBER() 按 loan_id 分区、按 t 排序，取 rn=1。
--      (ROW_NUMBER + CTE)

-- Q11. 计算每笔贷款在每个月的「最近 3 个月滚动平均余额(ead)」。
--      提示：AVG() OVER (PARTITION BY loan_id ORDER BY t ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
--      (窗口聚合)

-- Q12. 找出每类产品里放款金额(orig_amount)最大的 3 笔贷款。
--      提示：ROW_NUMBER() OVER (PARTITION BY product ORDER BY orig_amount DESC)
--      (分区排名)

-- ===================== Level 4 · 业务综合（面试级）=====================
-- Q13. 迁徙率矩阵：用 monthly 的 prev_state → state，统计状态迁移计数
--      （每个上期状态转移到每个本期状态各有多少笔）。
--      (GROUP BY 两个维度)

-- Q14. FICO 分段坏账率：把 FICO 分成 5 段，统计每段的贷款笔数和违约率
--      （是否出现在 defaults 表）。分段：<600 / 600-660 / 660-720 / 720-780 / >=780。
--      (CASE WHEN 分箱 + LEFT JOIN + 条件聚合)

-- Q15. 每个产品的「不良曝光率」：观察期内发生过逾期(dpd>=30)的贷款占该产品贷款总数的比例。
--      提示：LEFT JOIN 一个「出现过 dpd>=30 的 loan_id 去重」子查询。
--      (DISTINCT 子查询 + LEFT JOIN + 条件聚合)
