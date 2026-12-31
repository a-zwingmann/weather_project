CREATE OR ALTER VIEW [analytics].[temperature_monthly]
AS
SELECT   DATEFROMPARTS(YEAR(date), MONTH(date), 1) AS month_date,
         longitude,
         latitude,
         avg(temperature) AS avg_temperature
FROM     dbo.weather
GROUP BY DATEFROMPARTS(YEAR(date), MONTH(date), 1), longitude, latitude;