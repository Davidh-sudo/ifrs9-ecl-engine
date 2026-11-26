-- ============================================================
--  参考答案 + 每题预期结果表（先自己写，写不出来再看）
--  运行：python sql_lab/run.py        依次执行并打印每道题结果
--  练习器：answer N                   看单题答案和预期结果
--  ★ 结果基于默认库（--loans 3000 --seed 42）。如果你重建数据库时
--    改了参数，数字会变，但表结构和写法不变。
-- ============================================================
-- Q1
SELECT loan_id, product, fico, orig_amount FROM loans LIMIT 10;

-- 结果：
--  loan_id  product      fico  orig_amount
--  -------  -----------  ----  -----------
--  0        consumer     757   87063.13   
--  1        credit_card  593   36423.15   
--  2        credit_card  635   32809.23   
--  3        mortgage     680   621247.61  
--  4        consumer     742   164417.23  
--  5        credit_card  718   40361.99   
--  6        mortgage     661   542550.57  
--  7        credit_card  623   26532.0    
--  8        credit_card  744   25164.31   
--  9        consumer     749   39455.58   

0.5	-- Q2
SELECT COUNT(*) AS n_loans, ROUND(AVG(fico), 1) AS avg_fico FROM loans;

-- 结果：
--  n_loans  avg_fico
--  -------  --------
--  3000     690.2   

0.5	-- Q3
SELECT product, COUNT(*) AS n_loans, ROUND(AVG(orig_amount), 0) AS avg_amount
FROM loans
GROUP BY product
ORDER BY n_loans DESC;

-- ★ 排序陷阱（你在练习中踩到的）：ORDER BY 不能用单引号引用别名！
--   'number of loans' 是字符串常量，每行排序键都相同 = 等于没排序，
--   你看到的顺序只是 SQLite 对相等键的偶然输出顺序。
--   铁律：单引号 = 字符串值；双引号 = 标识符（列名/别名）。
--   正确写法三选一：
--     ORDER BY "number of loans" DESC   （双引号引用别名）
--     ORDER BY COUNT(*) DESC            （直接按聚合函数，最稳）
--     ORDER BY 2 DESC                   （按第 2 列的位置）

-- 结果：
--  product      n_loans  avg_amount
--  -----------  -------  ----------
--  consumer     1183     52936.0   
--  credit_card  918      34608.0   
--  mortgage     899      659479.0  

1	-- Q4
SELECT COUNT(*) AS n_low_fico, ROUND(AVG(dti), 3) AS avg_dti
FROM loans
WHERE fico < 600;

-- 结果：
--  n_low_fico  avg_dti
--  ----------  -------
--  248         0.356  

1	-- Q5
SELECT loan_id, product, orig_amount, fico
FROM loans
ORDER BY orig_amount DESC
LIMIT 5;

-- 结果：
--  loan_id  product   orig_amount  fico
--  -------  --------  -----------  ----
--  739      mortgage  2476395.1    721 
--  1723     mortgage  1906336.78   743 
--  2370     mortgage  1906277.78   726 
--  997      mortgage  1903735.2    708 
--  2692     mortgage  1767639.19   809 

-- Q6
SELECT l.product,
       COUNT(*) AS n,
       ROUND(AVG(CASE WHEN m.dpd >= 30 THEN 1.0 ELSE 0.0 END), 4) AS delinq_rate
FROM monthly m
JOIN loans l ON m.loan_id = l.loan_id
WHERE m.t = (SELECT MAX(t) FROM monthly)
GROUP BY l.product
ORDER BY delinq_rate DESC;

-- 结果：
--  product      n    delinq_rate
--  -----------  ---  -----------
--  credit_card  555  0.0288     
--  consumer     72   0.0278     
--  mortgage     536  0.0224     

-- Q7
SELECT l.product, COUNT(*) AS n_defaults, ROUND(AVG(d.lgd), 4) AS avg_lgd
FROM defaults d
JOIN loans l ON d.loan_id = l.loan_id
GROUP BY l.product
ORDER BY n_defaults DESC;

-- 结果：
--  product      n_defaults  avg_lgd
--  -----------  ----------  -------
--  mortgage     103         0.5699 
--  credit_card  97          0.5142 
--  consumer     72          0.5083 

-- Q8
SELECT COUNT(*) AS n_early_default,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM loans), 2) AS pct_of_loans
FROM defaults d
JOIN loans l ON d.loan_id = l.loan_id
WHERE d.default_t - l.origin_t <= 12;

-- 结果：
--  n_early_default  pct_of_loans
--  ---------------  ------------
--  115              3.83        

-- Q9
SELECT ROUND(AVG(l.fico), 1) AS avg_fico
FROM loans l
WHERE l.product = 'credit_card'
  AND l.loan_id IN (SELECT DISTINCT loan_id FROM monthly WHERE util > 0.8);

-- 结果：
--  avg_fico
--  --------
--  693.9   

-- Q10
WITH ranked AS (
  SELECT loan_id, t, dpd,
         ROW_NUMBER() OVER (PARTITION BY loan_id ORDER BY t) AS rn
  FROM monthly
  WHERE dpd >= 30
)
SELECT loan_id, t AS first_delinq_t
FROM ranked
WHERE rn = 1
ORDER BY t
LIMIT 10;

-- 结果：
--  loan_id  first_delinq_t
--  -------  --------------
--  1937     0             
--  1653     1             
--  448      2             
--  247      3             
--  2772     3             
--  65       4             
--  787      4             
--  990      4             
--  1662     4             
--  1278     5             

-- Q11
SELECT loan_id, t, ead,
       ROUND(AVG(ead) OVER (PARTITION BY loan_id ORDER BY t
                            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 2) AS roll3_ead
FROM monthly
WHERE loan_id <= 5
ORDER BY loan_id, t
LIMIT 25;

-- 结果：
--  loan_id  t   ead       roll3_ead
--  -------  --  --------  ---------
--  0        13  83787.61  83787.61 
--  0        14  80483.4   82135.51 
--  0        15  77150.25  80473.75 
--  0        16  73787.91  77140.52 
--  0        17  70396.11  73778.09 
--  0        18  66974.62  70386.21 
--  0        19  63523.15  66964.63 
--  0        20  60041.46  63513.08 
--  0        21  56529.27  60031.29 
--  1        22  36060.34  36060.34 
--  ... (共 25 行，仅显示前 10 行)

-- Q12
SELECT product, loan_id, orig_amount
FROM (
  SELECT product, loan_id, orig_amount,
         ROW_NUMBER() OVER (PARTITION BY product ORDER BY orig_amount DESC) AS rn
  FROM loans
) t
WHERE rn <= 3
ORDER BY product, orig_amount DESC;

-- 结果：
--  product      loan_id  orig_amount
--  -----------  -------  -----------
--  consumer     1003     263371.7   
--  consumer     1643     245315.59  
--  consumer     66       224224.47  
--  credit_card  2179     286891.3   
--  credit_card  1192     179779.39  
--  credit_card  387      155306.27  
--  mortgage     739      2476395.1  
--  mortgage     1723     1906336.78 
--  mortgage     2370     1906277.78 

-- Q13
SELECT prev_state, state, COUNT(*) AS cnt
FROM monthly
WHERE prev_state IS NOT NULL
GROUP BY prev_state, state
ORDER BY prev_state, state;

-- 结果：
--  prev_state  state    cnt   
--  ----------  -------  ------
--  CURRENT     CURRENT  102479
--  CURRENT     DEFAULT  6     
--  CURRENT     DPD30    699   
--  DEFAULT     DEFAULT  3039  
--  DPD30       CURRENT  280   
--  DPD30       DEFAULT  42    
--  DPD30       DPD60    365   
--  DPD60       CURRENT  138   
--  DPD60       DEFAULT  224   

-- Q14
SELECT CASE
         WHEN l.fico < 600 THEN '<600'
         WHEN l.fico < 660 THEN '600-660'
         WHEN l.fico < 720 THEN '660-720'
         WHEN l.fico < 780 THEN '720-780'
         ELSE '>=780'
       END AS fico_bucket,
       COUNT(*) AS n_loans,
       ROUND(100.0 * SUM(CASE WHEN d.loan_id IS NOT NULL THEN 1 ELSE 0 END) / COUNT(*), 2) AS default_rate_pct
FROM loans l
LEFT JOIN defaults d ON l.loan_id = d.loan_id
GROUP BY fico_bucket
ORDER BY fico_bucket;

-- 结果：
--  fico_bucket  n_loans  default_rate_pct
--  -----------  -------  ----------------
--  600-660      680      13.97           
--  660-720      1091     7.33            
--  720-780      743      5.79            
--  <600         248      19.76           
--  >=780        238      2.1             

-- Q15
SELECT l.product,
       COUNT(DISTINCT l.loan_id) AS n_loans,
       SUM(CASE WHEN bad.loan_id IS NOT NULL THEN 1 ELSE 0 END) AS n_ever_delinq,
       ROUND(100.0 * SUM(CASE WHEN bad.loan_id IS NOT NULL THEN 1 ELSE 0 END) / COUNT(DISTINCT l.loan_id), 2) AS delinq_rate_pct
FROM loans l
LEFT JOIN (SELECT DISTINCT loan_id FROM monthly WHERE dpd >= 30) bad
  ON l.loan_id = bad.loan_id
GROUP BY l.product
ORDER BY delinq_rate_pct DESC;

-- 结果：
--  product      n_loans  n_ever_delinq  delinq_rate_pct
--  -----------  -------  -------------  ---------------
--  mortgage     899      227            25.25          
--  credit_card  918      214            23.31          
--  consumer     1183     198            16.74          
