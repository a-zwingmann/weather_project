CREATE OR ALTER VIEW [analytics].[cold_days_yearly]
AS
SELECT   YEAR(date) AS year,
         longitude,
         latitude,
         count(date) AS cnt_days
FROM     dbo.weather
WHERE    temperature < 0
GROUP BY YEAR(date), longitude, latitude;