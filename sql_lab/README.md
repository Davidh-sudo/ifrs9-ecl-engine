# SQL 练习模块 · 边做项目边补 SQL

把 IFRS 9 项目里生成的数据落地成 SQLite 数据库，用**你项目里真实的数据结构**练风控岗最核心的 SQL 三板斧：`JOIN 多表关联` + `GROUP BY 聚合` + `窗口函数`。

## 为什么是 SQLite

- Python 自带 `sqlite3`，**零安装、零配置**，不用装 MySQL/PG；
- 语法和银行里用的 SQL 高度一致（JOIN / 窗口函数 / 子查询都通用）；
- 数据就是你自己项目的数据，练 SQL 的同时把 IFRS 9 的数据结构也吃透了。

## 三步上手

**推荐：双击 `sql_lab/start.bat`**，直接进入交互式练习器（下面第 2 步），零命令。

或者用命令行（在项目根目录 `01-ifrs9-ecl-engine` 下）：

```bash
cd "C:/Users/David Huang/WorkBuddy/2026-09-24-11-55-13/credit-risk-portfolio/projects/01-ifrs9-ecl-engine"

# 1.（已建好可跳过）生成数据库：python sql_lab/build_db.py --loans 3000

# 2. 进入练习器：在这里敲 SQL、立刻看结果
python sql_lab/practice.py

# 3. 看参考答案 / 批量核对结果
python sql_lab/run.py            # 跑全部 15 题
python sql_lab/run.py --q 6 10   # 只跑第 6、10 题
```

### 练习器里能敲的命令

| 输入            | 作用                          |
| ------------- | --------------------------- |
| `SELECT ...;` | 单行 SQL，分号结尾回车执行             |
| 多行 SQL        | 回车换行继续写，**空行回车 = 执行**       |
| `show`        | 列出全部 15 道题                  |
| `show 6`      | 显示第 6 题题目                   |
| `answer 6`    | 显示第 6 题参考答案 + 预期结果表（先自己写再看） |
| `tables`      | 查看四张表的字段                    |
| `cancel`      | 放弃当前没写完的 SQL，重新来            |
| `quit`        | 退出                          |

> 卡住救急：任何时候敲 `cancel` 放弃重写，敲 `quit` 直接退出——不会再出现"卡在 `->` 出不来"的情况。

## 四张表

| 表          | 含义     | 粒度         | 关键字段                                                       |
| ---------- | ------ | ---------- | ---------------------------------------------------------- |
| `loans`    | 贷款静态属性 | 每笔贷款 1 行   | product, term, orig_amount, rate, fico, ltv, dti, origin_t |
| `monthly`  | 逐月账龄面板 | 每笔贷款每月 1 行 | mob, dpd, state, prev_state, ead, util                     |
| `defaults` | 违约事件   | 每笔违约 1 行   | default_t, ead_at_default, lgd                             |
| `macro`    | 宏观序列   | 每月 1 行     | unemp, hpi, hpi_yoy, stress                                |

`state` 取值：`CURRENT` / `DPD30` / `DPD60` / `DEFAULT`（对应逾期 0 / 30 / 60 / 90 天）。

## 题目覆盖的语法点（= 风控面试必考）

| Level | 题目      | 语法点                                                 |
| ----- | ------- | --------------------------------------------------- |
| 1 取数  | Q1–Q5   | SELECT / WHERE / GROUP BY / ORDER BY / LIMIT / 聚合函数 |
| 2 关联  | Q6–Q9   | JOIN、子查询、标量子查询、IN                                   |
| 3 窗口  | Q10–Q12 | ROW_NUMBER、CTE、聚合 OVER、ROWS BETWEEN                 |
| 4 综合  | Q13–Q15 | 迁徙率矩阵、CASE WHEN 分箱、条件聚合                             |

做完这 15 题，你就掌握了风控数据岗日常取数的 80% 技能。剩下的 20%（建表 DDL、索引、存储过程）等入职遇到再补即可。
