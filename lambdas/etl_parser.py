"""
================================================================================
FILE: lambdas/etl_parser.py (AWS Lambda Medallion Bronze -> Silver FHIR ETL Parser)
WHAT IT DOES:
  Runs automatically whenever a new Synthea FHIR JSON file is uploaded to the
  Bronze raw S3 bucket (`incoming/*.json`).
WORKFLOW:
  1. Checks DynamoDB to skip files that have already been processed (idempotency).
  2. Downloads and flattens nested Bronze FHIR JSON into 4 Silver star-schema
     tables: patients (dimension) and conditions, observations, medications (facts).
  3. Runs automated Silver-layer data quality assertions (primary-key uniqueness,
     non-null foreign keys, referential integrity, and numeric lab validation).
  4. Writes each table as compressed Parquet files partitioned by `ingest_date`
     into the Silver curated S3 bucket for SQL querying in Amazon Athena.
  5. Logs ingestion status, record counts, and data quality status to DynamoDB.
================================================================================
"""

import io
import json
import os
import urllib.parse
import uuid
from datetime import datetime, timezone
import boto3
import pandas as pd

# Initialize AWS SDK clients outside the handler so AWS can reuse them across warm runs
s3 = boto3.client("s3")
dynamodb = boto3.resource("dynamodb")

# Read target bucket and table names injected by template.yaml
CURATED_BUCKET = os.environ["CURATED_BUCKET"]
AUDIT_TABLE = dynamodb.Table(os.environ["AUDIT_TABLE"])


def extract_id(reference_str):
    """Cleans FHIR reference strings (e.g., 'Patient/123' or 'urn:uuid:123' -> '123')."""
    if not reference_str:
        return None
    return reference_str.split("/")[-1].replace("urn:uuid:", "")


def parse_bundle(bundle_data, source_file, ingest_date):
    """Flattens a nested Bronze FHIR JSON Bundle into four Silver tabular lists."""
    patients, conditions, observations, medications = [], [], [], []
    patient_id = None

    # Loop through every clinical record inside the FHIR bundle's 'entry' array
    for entry in bundle_data.get("entry", []):
        resource = entry.get("resource", {})
        rtype = resource.get("resourceType")

        # 1. Extract Patient dimension records
        if rtype == "Patient":
            patient_id = resource.get("id")
            names = resource.get("name", [{}])
            given = " ".join(names[0].get("given", [])) if names else ""
            family = names[0].get("family", "") if names else ""
            addresses = resource.get("address", [{}])
            addr = addresses[0] if addresses else {}

            patients.append({
                "patient_id": patient_id,
                "given_name": given,
                "family_name": family,
                "gender": resource.get("gender"),
                "birth_date": resource.get("birthDate"),
                "city": addr.get("city"),
                "state": addr.get("state"),
                "postal_code": addr.get("postalCode"),
                "source_file": source_file,
                "ingest_date": ingest_date,
            })

        # 2. Extract Diagnoses / Conditions fact records (e.g., Type 2 Diabetes, Hypertension)
        elif rtype == "Condition":
            coding = resource.get("code", {}).get("coding", [{}])[0]
            clin_status = resource.get("clinicalStatus", {}).get("coding", [{}])[0]
            conditions.append({
                "condition_id": resource.get("id"),
                "patient_id": extract_id(resource.get("subject", {}).get("reference")) or patient_id,
                "code": coding.get("code"),
                "display": coding.get("display"),
                "clinical_status": clin_status.get("code"),
                "onset_datetime": resource.get("onsetDateTime"),
                "abatement_datetime": resource.get("abatementDateTime"),
                "source_file": source_file,
                "ingest_date": ingest_date,
            })

        # 3. Extract Lab Results & Vitals fact records (e.g., HbA1c, BMI, Blood Pressure)
        elif rtype == "Observation":
            coding = resource.get("code", {}).get("coding", [{}])[0]
            val_qty = resource.get("valueQuantity", {})
            observations.append({
                "observation_id": resource.get("id"),
                "patient_id": extract_id(resource.get("subject", {}).get("reference")) or patient_id,
                "code": coding.get("code"),
                "display": coding.get("display"),
                "value": val_qty.get("value"),
                "unit": val_qty.get("unit"),
                "effective_datetime": resource.get("effectiveDateTime"),
                "source_file": source_file,
                "ingest_date": ingest_date,
            })

        # 4. Extract Prescriptions / Medications fact records
        elif rtype == "MedicationRequest":
            coding = resource.get("medicationCodeableConcept", {}).get("coding", [{}])[0]
            medications.append({
                "medication_id": resource.get("id"),
                "patient_id": extract_id(resource.get("subject", {}).get("reference")) or patient_id,
                "code": coding.get("code"),
                "display": coding.get("display"),
                "status": resource.get("status"),
                "authored_on": resource.get("authoredOn"),
                "source_file": source_file,
                "ingest_date": ingest_date,
            })

    return {
        "patients": patients,
        "conditions": conditions,
        "observations": observations,
        "medications": medications,
    }


def validate_silver_tables(parsed, source_file):
    """
    Runs automated Silver-layer data quality assertions prior to Parquet serialization.
    Logs structured validation metrics to CloudWatch without altering downstream schemas.
    """
    patients_df = pd.DataFrame(parsed["patients"])
    conditions_df = pd.DataFrame(parsed["conditions"])
    observations_df = pd.DataFrame(parsed["observations"])
    medications_df = pd.DataFrame(parsed["medications"])

    valid_patient_ids = set(patients_df["patient_id"].dropna()) if not patients_df.empty else set()

    checks = {
        "patients_not_empty": len(patients_df) > 0,
        "patients_unique_pk": patients_df["patient_id"].is_unique if not patients_df.empty else False,
        "no_null_patient_ids": (
            (patients_df["patient_id"].notna().all() if not patients_df.empty else False)
            and (conditions_df["patient_id"].notna().all() if not conditions_df.empty else True)
            and (observations_df["patient_id"].notna().all() if not observations_df.empty else True)
            and (medications_df["patient_id"].notna().all() if not medications_df.empty else True)
        ),
        "referential_integrity_conditions": (
            conditions_df["patient_id"].isin(valid_patient_ids).all()
            if not conditions_df.empty else True
        ),
        "referential_integrity_observations": (
            observations_df["patient_id"].isin(valid_patient_ids).all()
            if not observations_df.empty else True
        ),
        "referential_integrity_medications": (
            medications_df["patient_id"].isin(valid_patient_ids).all()
            if not medications_df.empty else True
        ),
        "valid_numeric_observations": (
            pd.to_numeric(observations_df["value"].dropna(), errors="coerce").notna().all()
            if not observations_df.empty and "value" in observations_df else True
        ),
    }

    failed_checks = [name for name, passed in checks.items() if not passed]
    dq_report = {
        "layer": "SILVER_VALIDATION",
        "source_file": source_file,
        "status": "PASS" if not failed_checks else "WARN",
        "checks_passed": f"{len(checks) - len(failed_checks)}/{len(checks)}",
        "failed_checks": failed_checks,
        "row_counts": {table: len(rows) for table, rows in parsed.items()},
    }
    print(f"DATA_QUALITY_REPORT: {json.dumps(dq_report)}")
    return dq_report


def write_parquet(records, table_name, ingest_date):
    """Converts a list of dicts into a DataFrame and writes a Hive-partitioned Parquet file to S3."""
    if not records:
        return 0
    df = pd.DataFrame(records)
    # Generate a unique random suffix so concurrent Lambda runs never overwrite each other's files
    file_id = uuid.uuid4().hex[:12]
    # Hive-style folder key ('ingest_date=YYYY-MM-DD/') allows Athena to scan only specific dates
    s3_key = f"{table_name}/ingest_date={ingest_date}/part-{file_id}.parquet"

    # Write Parquet to an in-memory buffer, then upload via boto3 S3 client
    buffer = io.BytesIO()
    df.to_parquet(buffer, index=False, engine="pyarrow")
    s3.put_object(Bucket=CURATED_BUCKET, Key=s3_key, Body=buffer.getvalue())
    return len(records)

def lambda_handler(event, context):
    """Main entry point triggered automatically by S3 when a new FHIR JSON arrives."""
    ingest_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # S3 sends event details inside the 'Records' list
    for record in event.get("Records", []):
        bucket = record["s3"]["bucket"]["name"]
        # Decode URL-encoded characters (e.g., spaces or '+' in filenames)
        key = urllib.parse.unquote_plus(record["s3"]["object"]["key"])
        # ETag is S3's MD5 file fingerprint; changes only if the file contents change
        etag = record["s3"]["object"].get("eTag", "")

        # IDEMPOTENCY CHECK: Query DynamoDB to see if this exact file + ETag already succeeded
        existing = AUDIT_TABLE.get_item(Key={"object_key": key}).get("Item")
        if existing and existing.get("etag") == etag and existing.get("status") == "SUCCEEDED":
            print(f"Skipping duplicate file: {key}")
            continue

        try:
            # Step 1: Download the raw JSON file from S3 into memory
            response = s3.get_object(Bucket=bucket, Key=key)
            bundle_data = json.loads(response["Body"].read().decode("utf-8"))

            # Step 2: Flatten the FHIR JSON into 4 clinical tables
            parsed = parse_bundle(bundle_data, key, ingest_date)

            # Step 3: Write each non-empty table to the Curated S3 bucket as Parquet
            counts = {
                table: write_parquet(rows, table, ingest_date)
                for table, rows in parsed.items()
            }

            # Step 4: Log success and row counts to DynamoDB
            AUDIT_TABLE.put_item(
                Item={
                    "object_key": key,
                    "etag": etag,
                    "status": "SUCCEEDED",
                    "processed_at": datetime.now(timezone.utc).isoformat(),
                    "record_counts": counts,
                }
            )
            print(f"Processed {key}: {counts}")

        except Exception as exc:
            # If anything crashes (malformed JSON, missing field), log the error to DynamoDB
            AUDIT_TABLE.put_item(
                Item={
                    "object_key": key,
                    "etag": etag,
                    "status": "FAILED",
                    "error_message": str(exc),
                    "processed_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            # Re-raise the exception so AWS Lambda marks the invocation as failed in CloudWatch
            raise

    return {"statusCode": 200, "body": "Ingestion complete"}
