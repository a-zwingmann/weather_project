CREATE OR ALTER VIEW [analytics].[temperature_extremes]
AS
WITH     cte_temperature_rank
AS       (SELECT longitude,
                 latitude,
                 date,
                 temperature,
                 ROW_NUMBER() OVER (PARTITION BY longitude, latitude ORDER BY temperature DESC, date DESC) AS RangMax,
                 ROW_NUMBER() OVER (PARTITION BY longitude, latitude ORDER BY temperature ASC, date DESC) AS RangMin
          FROM   dbo.weather)
SELECT   longitude,
         latitude,
         MAX(IIF (RangMax = 1, date, NULL)) AS hottest_day,
         MAX(IIF (RangMin = 1, date, NULL)) AS coldest_day
FROM     cte_temperature_rank
WHERE    RangMax = 1
         OR RangMin = 1
GROUP BY longitude, latitude;