/* ============================================================================
   02_create_views.sql
   Creates the 3 de-identified clinical semantic views used by analysts and
   the Amazon Bedrock Text-to-SQL assistant.
   ============================================================================ */

/* View 1: Active Chronic Conditions + Demographics (Excludes acute infections & social tags) */
CREATE OR REPLACE VIEW fhir_lakehouse_dev.vw_chronic_conditions AS
SELECT
  c.condition_id,
  c.patient_id,
  p.gender,
  DATE_DIFF('year', CAST(p.birth_date AS DATE), CURRENT_DATE) AS age_years,
  p.city,
  p.state,
  c.code AS snomed_code,
  c.display AS condition_name,
  c.clinical_status,
  CAST(SUBSTR(c.onset_datetime, 1, 10) AS DATE) AS onset_date
FROM fhir_lakehouse_dev.conditions c
JOIN fhir_lakehouse_dev.patients p
  ON c.patient_id = p.patient_id
WHERE c.clinical_status = 'active'
  AND LOWER(c.display) NOT LIKE '%viral sinusitis%'
  AND LOWER(c.display) NOT LIKE '%acute bronchitis%'
  AND LOWER(c.display) NOT LIKE '%streptococcal sore throat%'
  AND LOWER(c.display) NOT LIKE '%otitis media%'
  AND LOWER(c.display) NOT LIKE '%finding%'
  AND LOWER(c.display) NOT LIKE '%employment%'
  AND LOWER(c.display) NOT LIKE '%education%';


/* View 2: Standardized Chronic Medications (Strips dosage text & excludes routine OTC/antibiotics) */
CREATE OR REPLACE VIEW fhir_lakehouse_dev.vw_clean_medications AS
SELECT
  m.medication_id,
  m.patient_id,
  m.code AS rxnorm_code,
  TRIM(REGEXP_REPLACE(m.display, '(?i)\s+\d+(\.\d+)?\s*(MG|ML|MCG|UNT|ACTUAT).*$', '')) AS clean_drug_name,
  m.display AS full_prescription_text,
  m.status,
  CAST(SUBSTR(m.authored_on, 1, 10) AS DATE) AS prescribed_date
FROM fhir_lakehouse_dev.medications m
WHERE LOWER(m.display) NOT LIKE '%acetaminophen%'
  AND LOWER(m.display) NOT LIKE '%ibuprofen%'
  AND LOWER(m.display) NOT LIKE '%amoxicillin%'
  AND LOWER(m.display) NOT LIKE '%azithromycin%';


/* View 3: Deduplicated Latest Biomarkers (Keeps each patient's single most recent lab/vital reading) */
CREATE OR REPLACE VIEW fhir_lakehouse_dev.vw_latest_biomarkers AS
WITH ranked_obs AS (
  SELECT
    o.patient_id,
    o.code AS loinc_code,
    o.display AS biomarker_name,
    o.value,
    o.unit,
    SUBSTR(o.effective_datetime, 1, 19) AS recorded_at,
    ROW_NUMBER() OVER (
      PARTITION BY o.patient_id, o.code
      ORDER BY o.effective_datetime DESC
    ) AS rn
  FROM fhir_lakehouse_dev.observations o
  WHERE o.value IS NOT NULL
)

SELECT
  patient_id,
  loinc_code,
  biomarker_name,
  value,
  unit,
  recorded_at
FROM ranked_obs
WHERE rn = 1;