-- Sample starter load for 2019 staging tables (replace with real 2019 source extracts)

MERGE INTO WEATHER_STAGING_2019 w
USING (
  SELECT DATE '2019-01-01' AS OBS_DATE, 'KUL' AS LOCATION_CODE, 'Greater Kuala Lumpur' AS LOCATION_NAME,
         'RAIN' AS WEATHER_LABEL, 12.4 AS RAINFALL_MM, 29.1 AS TEMP_C, 'NONE' AS WARNING_LEVEL,
         'MET Malaysia' AS SOURCE_NAME, 'https://www.met.gov.my/' AS SOURCE_URL FROM dual
  UNION ALL
  SELECT DATE '2019-01-02', 'KUL', 'Greater Kuala Lumpur', 'CLOUDY', 0.0, 30.2, 'NONE',
         'MET Malaysia', 'https://www.met.gov.my/' FROM dual
  UNION ALL
  SELECT DATE '2019-06-05', 'KUL', 'Greater Kuala Lumpur', 'RAIN', 21.5, 28.3, 'YELLOW',
         'MET Malaysia', 'https://www.met.gov.my/' FROM dual
) s
ON (w.OBS_DATE = s.OBS_DATE AND NVL(w.LOCATION_CODE, '-') = NVL(s.LOCATION_CODE, '-'))
WHEN MATCHED THEN UPDATE SET
  w.LOCATION_NAME = s.LOCATION_NAME,
  w.WEATHER_LABEL = s.WEATHER_LABEL,
  w.RAINFALL_MM = s.RAINFALL_MM,
  w.TEMP_C = s.TEMP_C,
  w.WARNING_LEVEL = s.WARNING_LEVEL,
  w.SOURCE_NAME = s.SOURCE_NAME,
  w.SOURCE_URL = s.SOURCE_URL
WHEN NOT MATCHED THEN INSERT (
  OBS_DATE, LOCATION_CODE, LOCATION_NAME, WEATHER_LABEL, RAINFALL_MM, TEMP_C, WARNING_LEVEL, SOURCE_NAME, SOURCE_URL
) VALUES (
  s.OBS_DATE, s.LOCATION_CODE, s.LOCATION_NAME, s.WEATHER_LABEL, s.RAINFALL_MM, s.TEMP_C, s.WARNING_LEVEL, s.SOURCE_NAME, s.SOURCE_URL
);

MERGE INTO SERVICE_STAGING_2019 t
USING (
  SELECT DATE '2019-01-07' AS EVENT_DATE, 'RAIL_LRT_KJ' AS MODE_NAME, 'Service Delay' AS EVENT_TYPE,
         'Medium' AS SEVERITY, 'Peak-hour signal delay reported on selected segments' AS DESCRIPTION,
         'MyRapid' AS SOURCE_NAME, 'https://myrapid.com.my/' AS SOURCE_URL FROM dual
  UNION ALL
  SELECT DATE '2019-06-04', 'RAIL_MRT_KAJANG', 'Service Advisory', 'Low',
         'Holiday eve advisory for increased passenger trips', 'MyRapid', 'https://myrapid.com.my/' FROM dual
  UNION ALL
  SELECT DATE '2019-09-16', 'BUS_RAPID_KL', 'Service Adjustment', 'Low',
         'Malaysia Day timetable adjustment', 'MyRapid', 'https://myrapid.com.my/' FROM dual
) s
ON (t.EVENT_DATE = s.EVENT_DATE AND t.EVENT_TYPE = s.EVENT_TYPE AND t.SOURCE_NAME = s.SOURCE_NAME)
WHEN MATCHED THEN UPDATE SET
  t.MODE_NAME = s.MODE_NAME,
  t.SEVERITY = s.SEVERITY,
  t.DESCRIPTION = s.DESCRIPTION,
  t.SOURCE_URL = s.SOURCE_URL
WHEN NOT MATCHED THEN INSERT (
  EVENT_DATE, MODE_NAME, EVENT_TYPE, SEVERITY, DESCRIPTION, SOURCE_NAME, SOURCE_URL
) VALUES (
  s.EVENT_DATE, s.MODE_NAME, s.EVENT_TYPE, s.SEVERITY, s.DESCRIPTION, s.SOURCE_NAME, s.SOURCE_URL
);

COMMIT;

-- Then run mapping into context tables:
-- @sql/context_mapping_2019.sql
