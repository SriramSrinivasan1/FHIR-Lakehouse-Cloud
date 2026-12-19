"""
================================================================================
FILE: lambdas/query_handler.py (Serverless Text-to-SQL + Bedrock Guardrail Handler)
WHAT IT DOES:
  Hosts the cloud API endpoint for your Conversational Clinical Lakehouse.
  When an authenticated client sends a plain-English question via HTTP POST:
    1. generate_sql()      - Calls Amazon Bedrock with your PII/PHI Guardrail
                             attached to translate English -> read-only SQL.
    2. run_athena_query()  - Executes the SQL against Amazon Athena (`us-east-2`)
                             and records latency + bytes scanned.
    3. summarize_results() - Calls Bedrock (also protected by the Guardrail) to
                             turn raw rows into a plain-English clinical summary.
    4. lambda_handler()    - Parses the HTTP request, logs structured JSON
                             observability telemetry to CloudWatch, and returns
                             the response payload.
================================================================================
"""

import json
import os
import re
import time
import boto3

# Configuration injected automatically by AWS SAM from template.yaml
REGION = os.environ.get("AWS_REGION", "us-east-2")
DATABASE = os.environ["GLUE_DATABASE"]
OUTPUT_LOCATION = os.environ["ATHENA_OUTPUT_LOCATION"]
MODEL_ID = os.environ.get("MODEL_ID", "us.anthropic.claude-sonnet-4-6")
GUARDRAIL_ID = os.environ["GUARDRAIL_ID"]
GUARDRAIL_VERSION = os.environ["GUARDRAIL_VERSION"]

# Initialize reusable AWS SDK clients outside the handler for warm-start speed
bedrock = boto3.client("bedrock-runtime", region_name=REGION)
athena = boto3.client("athena", region_name=REGION)

# Semantic schema context: restricts the LLM to your three de-identified views
SCHEMA_CONTEXT = """
Database: fhir_lakehouse_dev (Amazon Athena / Presto SQL)

1. View: vw_chronic_conditions
   Columns: condition_id (string), patient_id (string), gender (string), age_years (bigint),
            city (string), state (string), snomed_code (string), condition_name (string),
            clinical_status (string), onset_date (date)
   Note: When asked for medical conditions or disorders, filter out non-disorder tags using
         `LOWER(condition_name) NOT LIKE '%(situation)%'`.

2. View: vw_clean_medications
   Columns: medication_id (string), patient_id (string), rxnorm_code (string),
            clean_drug_name (string), full_prescription_text (string), status (string),
            prescribed_date (date)

3. View: vw_latest_biomarkers
   Columns: patient_id (string), loinc_code (string), biomarker_name (string),
            value (double), unit (string), recorded_at (string)
"""

# System prompt enforcing Presto/Athena dialect and read-only SELECT constraints
SYSTEM_PROMPT = f"""You are a clinical data engineer writing read-only Amazon Athena SQL queries.
Use ONLY the views and columns defined below:
{SCHEMA_CONTEXT}

Rules:
- Output ONLY a single valid Presto/Athena SELECT query wrapped in ```sql ... ``` tags.
- Never use INSERT, UPDATE, DELETE, DROP, CREATE, or ALTER.
- Use LOWER(column) LIKE '%term%' for text matching on condition_name, biomarker_name, or clean_drug_name.
- Always include a LIMIT clause (default LIMIT 20).
"""


def generate_sql(question: str) -> tuple[str, dict]:
    """Translates English -> read-only Athena SQL while enforcing Bedrock Guardrails."""
    t0 = time.perf_counter()
    response = bedrock.converse(
        modelId=MODEL_ID,
        system=[{"text": SYSTEM_PROMPT}],
        messages=[{"role": "user", "content": [{"text": question}]}],
        inferenceConfig={"temperature": 0.0, "maxTokens": 512},
        # Attaches your AWS::Bedrock::Guardrail to scan inputs/outputs for PII/PHI & prompt attacks
        guardrailConfig={
            "guardrailIdentifier": GUARDRAIL_ID,
            "guardrailVersion": GUARDRAIL_VERSION,
        },
    )

    # Reject immediately if AWS Bedrock Guardrail intervened on PII/PHI or prompt injection
    if response.get("stopReason") == "guardrail_intervened":
        raise ValueError("Request blocked by Amazon Bedrock PII/PHI or Safety Guardrail.")

    sql_gen_ms = round((time.perf_counter() - t0) * 1000, 1)
    usage = response.get("usage", {})

    # Extract SQL from markdown code fences
    raw_text = response["output"]["message"]["content"][0]["text"]
    match = re.search(r"```sql\s*(.*?)\s*```", raw_text, re.DOTALL | re.IGNORECASE)
    sql = match.group(1).strip() if match else raw_text.strip()

    # Secondary defense-in-depth guardrail: block any non-SELECT/WITH SQL statements
    if not re.match(r"^\s*(SELECT|WITH)\b", sql, re.IGNORECASE):
        raise ValueError("Blocked non-SELECT SQL or unanswerable out-of-scope query.")

    return sql, {
        "sql_gen_ms": sql_gen_ms,
        "input_tokens": usage.get("inputTokens", 0),
        "output_tokens": usage.get("outputTokens", 0),
    }


def run_athena_query(sql: str) -> tuple[list, list, dict]:
    """Submits SQL to Amazon Athena, polls until completion, and returns rows + scan stats."""
    t0 = time.perf_counter()
    start = athena.start_query_execution(
        QueryString=sql,
        QueryExecutionContext={"Database": DATABASE},
        ResultConfiguration={"OutputLocation": OUTPUT_LOCATION},
    )
    qid = start["QueryExecutionId"]

    # Poll Athena every 1 second until query execution succeeds or fails
    while True:
        execution = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        state = execution["Status"]["State"]
        if state == "SUCCEEDED":
            stats = execution.get("Statistics", {})
            break
        if state in ("FAILED", "CANCELLED"):
            raise RuntimeError(f"Athena query failed: {execution['Status'].get('StateChangeReason')}")
        time.sleep(1)

    athena_ms = round((time.perf_counter() - t0) * 1000, 1)

    # Parse headers (row 0) and data rows (rows 1+)
    results = athena.get_query_results(QueryExecutionId=qid)
    rows = results["ResultSet"]["Rows"]
    headers = [col.get("VarCharValue", "") for col in rows[0]["Data"]]
    data = [[col.get("VarCharValue", "") for col in row["Data"]] for row in rows[1:]]

    return headers, data, {
        "athena_ms": athena_ms,
        "bytes_scanned": stats.get("DataScannedInBytes", 0),
    }


def summarize_results(question: str, headers: list, data: list) -> str:
    """Converts raw Athena query results into a plain-English clinical summary."""
    if not data:
        return "No matching clinical records were found for your question."

    table_text = " | ".join(headers) + "\n" + "\n".join(" | ".join(row) for row in data)
    prompt = f"""You are a clinical data assistant answering a user's question in plain English.
User Question: {question}

Query Results:
{table_text}

Rules:
- Summarize the findings clearly in plain English using bullet points or a concise paragraph.
- Cite the exact figures from the table.
- Do NOT mention SQL, tables, views, or database internals.
- Briefly note that findings are based on synthetic FHIR patient records."""

    response = bedrock.converse(
        modelId=MODEL_ID,
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"temperature": 0.2, "maxTokens": 400},
        guardrailConfig={
            "guardrailIdentifier": GUARDRAIL_ID,
            "guardrailVersion": GUARDRAIL_VERSION,
        },
    )

    if response.get("stopReason") == "guardrail_intervened":
        raise ValueError("Response blocked by Amazon Bedrock PII/PHI Guardrail.")

    return response["output"]["message"]["content"][0]["text"].strip()


def lambda_handler(event, context):
    """HTTP API entry point invoked via IAM-authenticated Lambda Function URL."""
    try:
        # Parse JSON payload from the HTTP POST body
        body = json.loads(event.get("body") or "{}")
        question = body.get("question", "").strip()
        if not question:
            return {
                "statusCode": 400,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps({"error": "Missing 'question' in JSON body."}),
            }

        # Execute full Text-to-SQL -> Athena -> Plain-English Summary workflow
        sql, sql_metrics = generate_sql(question)
        headers, rows, athena_metrics = run_athena_query(sql)
        answer = summarize_results(question, headers, rows)

        payload = {
            "question": question,
            "answer": answer,
            "sql": sql,
            "headers": headers,
            "rows": rows,
            "metrics": {**sql_metrics, **athena_metrics},
        }

        # Emit structured JSON observability log to CloudWatch Logs
        print(json.dumps({"event": "QUERY_SUCCEEDED", "question": question, "metrics": payload["metrics"]}))

        return {
            "statusCode": 200,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(payload),
        }

    except Exception as exc:
        # Log blocked guardrail attempts or runtime errors cleanly for monitoring
        print(json.dumps({"event": "QUERY_BLOCKED_OR_FAILED", "error": str(exc)}))
        return {
            "statusCode": 400,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"error": str(exc)}),
        }