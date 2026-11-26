# Level 2 知识点 · JOIN 多表关联 + 子查询（Q6–Q9）

> Level 1 你只在一张表里取数；Level 2 开始要**同时拿两张甚至三张表**。
> 核心就两个新概念：**JOIN（把表拼起来）** 和 **子查询（先算小查询，结果喂给外层）**。
> 建议先做文末的「热身查询」建立手感，再做 Q6–Q9。

---

## 一、为什么需要 JOIN

数据是分散放的：`loans` 存贷款是谁的（产品、FICO），`monthly` 存每个月还了没（dpd），
`defaults` 存谁违约了（LGD）。要回答「信用卡产品的平均 LGD 是多少」，就得把 `loans` 和
`defaults` 拼起来——**JOIN 就是把两张表按一个公共字段拼成一张大表**。

类比你熟悉的 Excel：**JOIN = VLOOKUP 或「多表合并」**，公共字段（这里是 `loan_id`）就是匹配的"身份证号"。

---

## 二、JOIN 的语法和两种类型

```sql
SELECT ...
FROM 表A
INNER JOIN 表B ON 表A.loan_id = 表B.loan_id
```

`ON` 后面写"用什么字段匹配"。两种类型（Level 2 够用）：

| 类型 | 结果 | 本练习里的例子 |
|---|---|---|
| `INNER JOIN` | 只要**两边都匹配**的行（交集） | loans ⋈ defaults → 272 行（只违约的） |
| `LEFT JOIN` | **保留左表全部**，右表匹配不上的字段填 `NULL` | loans ⟕ defaults → 3000 行（含没违约的） |

关键区别记这张表就行：
- 想"只留违约的" → `INNER JOIN`（或 `JOIN`，SQLite 里 `JOIN` 默认就是 `INNER JOIN`）
- 想"保留所有贷款，顺便带上违约信息（没有就是 NULL）" → `LEFT JOIN`

---

## 三、本练习三张表怎么连

```
loans    (loan_id)  ── 1 对多 ──>  monthly   (loan_id)   一笔贷款 → 多个月
loans    (loan_id)  ── 1 对 0..1 ─> defaults  (loan_id)   只有违约的 272 笔才有记录
```

- **1 对多**：一笔贷款在 `monthly` 里有 72 行（72 个月）。JOIN 后行数会"翻倍"到 monthly 的行数。
- **1 对 0..1**：`defaults` 里只有违约的 272 笔。所以 `loans LEFT JOIN defaults` 时，
  那 2728 笔没违约的，右表字段是 `NULL`。

---

## 四、子查询（另一个难点）

**子查询 = 先跑一个查询，把结果当作外层查询的输入。** 两种形态：

1. **标量子查询**：返回"一个值"，用在比较里
   ```sql
   WHERE t = (SELECT MAX(t) FROM monthly)   -- 先算最大 t = 71，再拿它当条件
   ```

2. **IN 子查询**：返回"一列值"，判断某字段在不在里面
   ```sql
   WHERE loan_id IN (SELECT loan_id FROM defaults)   -- 在违约名单里的
   ```

   IN 可以读成"属于……这个集合"。

---

## 五、四个必避的坑

1. **用 `表名.字段` 消除歧义**：两张表都有 `loan_id`，必须写 `loans.loan_id` 或 `m.loan_id`，
   否则数据库不知道你要哪张表的。
2. **给表起别名**：`FROM loans l JOIN monthly m ON ...` 里的 `l`、`m` 就是别名，写起来更短。
3. **LEFT JOIN 的 NULL 要处理**：没违约的右表字段是 `NULL`，统计"违约率"时要用
   `CASE WHEN d.loan_id IS NOT NULL THEN 1 ELSE 0 END` 把 NULL 转成 0/1。
4. **一对多 JOIN 会翻倍行数**：算"平均余额"这种聚合时要先想清楚分组，否则会被重复行带偏。

---

## 六、热身查询（先跑这几条，建立手感）

在练习器里逐条跑，观察行数变化：

```sql
SELECT COUNT(*) FROM loans;                                          -- 3000
SELECT COUNT(*) FROM monthly;                                        -- 107272
SELECT COUNT(*) FROM loans l JOIN monthly m ON l.loan_id = m.loan_id; -- 107272（1对多翻倍）

SELECT l.loan_id, d.lgd FROM loans l LEFT JOIN defaults d
  ON l.loan_id = d.loan_id LIMIT 10;                                 -- 没违约的 lgd 是 NULL

SELECT COUNT(*) FROM loans WHERE loan_id IN
  (SELECT loan_id FROM defaults);                                    -- 272（IN 子查询）

SELECT MAX(t) FROM monthly;                                          -- 71（标量子查询）
```

跑完这四条，你就理解了：1 对多翻倍、LEFT JOIN 出 NULL、IN 子查询、标量子查询——这四件事就是 Q6–Q9 的全部零件。

---

## 七、Q6–Q9 破题思路（先自己想，卡住再看 answer N）

**Q6（每产品在最近一个月的逾期率）**
1. 用标量子查询找最近一个月：`WHERE m.t = (SELECT MAX(t) FROM monthly)`
2. `JOIN loans` 拿 product
3. 用 `CASE WHEN m.dpd >= 30 THEN 1.0 ELSE 0.0 END` 算逾期率（AVG 一下就是比例）
4. `GROUP BY product`

**Q7（每产品违约笔数 + 平均 LGD）**
1. `defaults JOIN loans`（用 INNER JOIN 就够，defaults 本来就都是违约的）
2. 违约笔数 = `COUNT(*)`，平均 LGD = `AVG(lgd)`
3. `GROUP BY product`

**Q8（放款后 12 个月内违约）**
1. `defaults JOIN loans`
2. 条件：`WHERE d.default_t - l.origin_t <= 12`
3. 算占比的分母是全部贷款：`(SELECT COUNT(*) FROM loans)`（又一个标量子查询）

**Q9（信用卡且历史 util>0.8 的平均 FICO）**
1. 先写 IN 子查询，找出 util>0.8 的 loan_id 集合
2. 外层：`WHERE product='credit_card' AND loan_id IN (子查询)`
3. `AVG(fico)` 就出来

---

## 一句话收尾

> JOIN 想清楚「取交集还是保留左表」，子查询想清楚「先算什么、结果喂给谁」，
> 剩下的就是拼 SQL 语法。Q6–Q9 每一道都是"一个 JOIN + 一个子查询 + 一个 GROUP BY"的组合。
