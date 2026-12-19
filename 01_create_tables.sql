/* ============================================================================
   01_create_tables.sql
   Registers the Glue Data Catalog database and 4 external Parquet tables
   with Athena Partition Projection ($0.00 Glue Crawler cost).
   BEFORE RUNNING: replace every <YOUR-ACCOUNT-ID> with your 12-digit AWS
   account ID (shown as CuratedBucketName in the `sam deploy` outputs).
   ============================================================================ */

CREATE DATABASE IF NOT EXISTS fhir_lakehouse_dev;

/* 1. Patient Demographics Table */
CREATE EXTERNAL TABLE IF NOT EXISTS fhir_lakehouse_dev.patients (
  patient_id STRING,
  given_name STRING,
  family_name STRING,
  gender STRING,
  birth_date STRING,
  city STRING,
  state STRING,
  postal_code STRING,
  source_file STRING
)
PARTITIONED BY (ingest_date STRING)
STORED AS PARQUET
LOCATION 's3://fhir-lakehouse-curated-dev-<YOUR-ACCOUNT-ID>/patients/'
TBLPROPERTIES (
  'projection.enabled' = 'true',
  'projection.ingest_date.type' = 'date',
  'projection.ingest_date.format' = 'yyyy-MM-dd',
  'projection.ingest_date.range' = '2026-01-01,NOW',
  'storage.location.template' = 's3://fhir-lakehouse-curated-dev-<YOUR-ACCOUNT-ID>/patients/ingest_date=${ingest_date}/'
);

/* 2. Clinical Conditions & Diagnoses Table */
CREATE EXTERNAL TABLE IF NOT EXISTS fhir_lakehouse_dev.conditions (
  condition_id STRING,
  patient_id STRING,
  code STRING,
  display STRING,
  clinical_status STRING,
  onset_datetime STRING,
  abatement_datetime STRING,
  source_file STRING
)
PARTITIONED BY (ingest_date STRING)
STORED AS PARQUET
LOCATION 's3://fhir-lakehouse-curated-dev-<YOUR-ACCOUNT-ID>/conditions/'
TBLPROPERTIES (
  'projection.enabled' = 'true',
  'projection.ingest_date.type' = 'date',
  'projection.ingest_date.format' = 'yyyy-MM-dd',
  'projection.ingest_date.range' = '2026-01-01,NOW',
  'storage.location.template' = 's3://fhir-lakehouse-curated-dev-<YOUR-ACCOUNT-ID>/conditions/ingest_date=${ingest_date}/'
);

/* 3. Lab Results & Vital Signs Table */
CREATE EXTERNAL TABLE IF NOT EXISTS fhir_lakehouse_dev.observations (
  observation_id STRING,
  patient_id STRING,
  code STRING,
  display STRING,
  value DOUBLE,
  unit STRING,
  effective_datetime STRING,
  source_file STRING
)
PARTITIONED BY (ingest_date STRING)
STORED AS PARQUET
LOCATION 's3://fhir-lakehouse-curated-dev-<YOUR-ACCOUNT-ID>/observations/'
TBLPROPERTIES (
  'projection.enabled' = 'true',
  'projection.ingest_date.type' = 'date',
  'projection.ingest_date.format' = 'yyyy-MM-dd',
  'projection.ingest_date.range' = '2026-01-01,NOW',
  'storage.location.template' = 's3://fhir-lakehouse-curated-dev-<YOUR-ACCOUNT-ID>/observations/ingest_date=${ingest_date}/'
);

/* 4. Prescribed Medications Table */
CREATE EXTERNAL TABLE IF NOT EXISTS fhir_lakehouse_dev.medications (
  medication_id STRING,
  patient_id STRING,
  code STRING,
  display STRING,
  status STRING,
  authored_on STRING,
  source_file STRING
)
PARTITIONED BY (ingest_date STRING)
STORED AS PARQUET
LOCATION 's3://fhir-lakehouse-curated-dev-<YOUR-ACCOUNT-ID>/medications/'
TBLPROPERTIES (
  'projection.enabled' = 'true',
  'projection.ingest_date.type' = 'date',
  'projection.ingest_date.format' = 'yyyy-MM-dd',
  'projection.ingest_date.range' = '2026-01-01,NOW',
  'storage.location.template' = 's3://fhir-lakehouse-curated-dev-<YOUR-ACCOUNT-ID>/medications/ingest_date=${ingest_date}/'
);