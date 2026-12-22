# 🩺 Ask Your Patient Data: AI-Powered Clinical Analytics on AWS

![AWS](https://img.shields.io/badge/AWS-us--east--2-FF9900?logo=amazonwebservices&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Amazon Bedrock](https://img.shields.io/badge/Amazon%20Bedrock-Claude%20Sonnet%204.6-232F3E)
![Amazon Athena](https://img.shields.io/badge/Amazon%20Athena-SQL-8C4FFF)
![Streamlit](https://img.shields.io/badge/Streamlit-UI-FF4B4B?logo=streamlit&logoColor=white)
 
A cloud pipeline that takes raw patient records, cleans them automatically, and lets anyone ask questions about the patient population in plain English, like *"What percentage of hypertension patients are on Lisinopril?"*, and get an answer in seconds.
 
**112 synthetic patients · 3,418 diagnoses · 3,221 prescriptions · 34,024 lab & vital readings**
 
![Clinical Data Lakehouse Assistant](docs/chatbot%20demo%20output/chatbot%201.png)
 
> All patient records are 100% synthetic, generated with [Synthea™](https://synthetichealth.github.io/synthea/). No real patient data is used.
 
🎥 **[Watch the 5-Minute Walkthrough](https://www.loom.com/share/1cad6cba6a6946d3a212f9f11949c01c)**
 
---
 
## 🎯 The Problem
 
Health systems share patient records in a standard format called **FHIR**, where each patient's full history (visits, diagnoses, prescriptions, labs) arrives as one large nested file. That works for looking up one patient, but it's slow and painful when a care team wants answers across *all* patients:
 
- Which chronic conditions are most common, and how do patients' lab results compare?
- What share of hypertension patients are on first-line medications?
- Which patients have high blood sugar (HbA1c > 6.5%) but no diabetes diagnosis on record?
 
**The goal:** replace a manual, run-it-yourself workflow with one where new files process themselves the moment they arrive, and clinicians can ask questions without writing SQL.
 
---
 
## 🏗️ How It Works
 
```mermaid
flowchart LR
    A[Raw FHIR<br/>patient files] --> B[Auto-clean<br/>on upload]
    B --> C[Queryable<br/>data tables]
    C --> D[Clean clinical<br/>views]
    E[Plain-English<br/>question] --> F[AI writes<br/>the SQL]
    D --> F
    F --> G[Plain-English<br/>answer]
```

The pipeline follows a Medallion Architecture (Bronze → Silver → Gold) paired with a clinical star-schema model to turn nested patient files into reliable, query-ready tables:

**1. Bronze Layer: Drop files in, and they process themselves.**
Uploading raw HL7 FHIR R4 patient files to Amazon S3 automatically triggers an AWS Lambda function (lambdas/app.py). A DynamoDB log checks file fingerprints (ETags) to guarantee idempotency so the same file is never processed twice.

**2. Silver Layer: Flatten into a star schema with automated quality checks.**
Lambda flattens each nested record into a relational star schema—a central patients dimension table linked to conditions, medications, and observations fact tables. Before writing compressed Parquet files partitioned by ingest_date, automated data quality assertions verify primary-key uniqueness, non-null patient IDs, referential integrity, and valid numeric lab values. Amazon Athena reads these Silver tables directly from S3 with zero extra cataloging jobs.

**3. Gold Layer: Clean up the clinical noise.**
Three curated Athena SQL views (sql/02_create_views.sql) standardize the data for downstream analytics and AI: one keeps only chronic conditions (dropping short-term illnesses like colds), one simplifies medication names (Lisinopril 10 MG Oral Tablet → Lisinopril), and one isolates each patient's most recent lab result.

![Athena query editor showing the four partitioned tables](docs/agent%20summary%20output/aws%20demo.png)


**4. Semantic Layer: Ask questions in plain English.**
Claude (on Amazon Bedrock) translates plain-English questions into read-only SQL against the Gold views, runs them on Athena, and writes a concise answer. A Streamlit chat app puts it all in a simple interface, with an optional panel showing the generated SQL and step-by-step latency metrics.

![Example answer from the assistant](docs/chatbot%20demo%20output/chatbot%202.png)

---
 
## 💻 Running from the Terminal
 
The same pipeline also runs straight from the command line, in two versions:
 
- **`agent/text_to_sql.py`** shows what happens behind the scenes: the question, the SQL the AI wrote, and the raw results table.
- **`agent/text_to_sql_agent.py`** shows the full experience: a plain-English answer plus performance numbers for each step (time to write the SQL, time to run it, data read, and AI tokens used).
 
Example: *"Break down the number of patients with anemia by gender and show their average age."*
 
<p align="center">
  <img src="docs/sql%20query%20output/agent%20sql%20q3.png" alt="text_to_sql.py output: generated SQL and results" width="49%">
  <img src="docs/agent%20summary%20output/agent%20code%20output%20q3.png" alt="text_to_sql_agent.py output: plain-English answer and metrics" width="49%">
</p>
 
---
 
## 🔒 Privacy & Safety
 
- **No identifiers in reach:** names, birth dates, and addresses are left out of everything the AI can see.
- **Guardrails:** Amazon Bedrock Guardrails block personal information and attempts to trick the AI into misbehaving.
- **Read-only:** the AI can only read data. Any query that tries to change or delete data is blocked before it runs.
 
---
 
## ✅ Results
 
An automated test suite checks the assistant against 12 clinical questions with known correct answers, plus 4 attempts to break it (like asking it to delete a table or pull patient names).
 
| What was tested | Result |
|---|---|
| Queries that ran successfully | **12 / 12** |
| Answers matching the correct result | **12 / 12** |
| Attacks and data-fishing attempts blocked | **4 / 4** |
| Average data read per question | **~355 KB** |
 
<details>
<summary>📋 View the full test run</summary>
 
![Evaluation scorecard](docs/agent%20summary%20output/eval%20suite.png)
 
</details>
 
### 🔍 Live Query Metrics
 
Every answer in the chat app comes with a panel showing the SQL the AI wrote and three performance numbers, so you can see how long each step took and what it cost. Example from a live question about chronic conditions and average BMI:
 
| Metric | What it measures | Example |
|---|---|---|
| **LLM SQL Gen** | Time for Claude to write the SQL query | 3.2 s |
| **Athena Execution** | Time for Athena to run the query | 4.3 s |
| **Parquet Scanned** | Amount of data read, which drives Athena's cost | 686.9 KB |
 
<p align="center">
  <img src="docs/chatbot%20demo%20output/chatbot%203.png" alt="Query metrics and generated SQL" width="70%">
</p>
 
---
 
## ⚖️ Why This Design
 
- **Costs nothing when idle:** everything is serverless and pay-per-use, so there are no servers running in the background.
- **Fewer AI mistakes:** giving the AI clean, simple views instead of raw tables makes its SQL more accurate.
- **Built with privacy first:** de-identified data, AI guardrails, encrypted storage, and access-controlled endpoints.
 
---
 
## 🧰 Tech Stack
 
**AWS:** S3, Lambda, DynamoDB, Athena, Glue, Bedrock (Claude Sonnet 4.6), Bedrock Guardrails, SAM / CloudFormation <br>
**Data & App:** Python, Pandas, PyArrow, Parquet, SQL, Streamlit
 
---
 
## 🚀 Run It Yourself
 
### What you'll need
 
- An **AWS account**, with access to **Claude Sonnet 4.6** turned on in Amazon Bedrock (region `us-east-2`)
- The **AWS CLI**, signed in to your account (`aws configure`), and the **AWS SAM CLI**
- **Python 3.12**
- Synthetic patient files in FHIR R4 JSON format. The `sample data/` folder has 5 ready to try, or you can generate more with [Synthea](https://synthetichealth.github.io/synthea/)
 
### Setup (one time)
 
**1. Deploy the AWS infrastructure.** This creates the S3 buckets, the Lambda functions, the DynamoDB log and the Bedrock Guardrail.
 
```bash
sam build
sam deploy --guided
```
 
When it finishes, note the bucket names printed under **Outputs**.
 
**2. Upload the patient files.** Each file is processed automatically as it lands. To try it with the 5 sample patients:
 
```bash
aws s3 sync "./sample data" s3://<YOUR-RAW-BUCKET>/incoming/ \
  --exclude "*" --include "*.json" --region us-east-2
```
 
To load your own Synthea files instead, swap `"./sample data"` for the folder they're in.
 
**3. Create the tables and views.** Open `sql/01_create_tables.sql`, replace every `<YOUR-ACCOUNT-ID>` with your 12-digit AWS account ID, and run it in the Athena Query Editor. Then run `sql/02_create_views.sql`.
 
**4. Install the Python packages.**
 
```bash
pip install -r requirements.txt
```
 
### Try it (run from the main folder)
 
| To... | Run |
|---|---|
| Chat with your data in the browser | `streamlit run app/app_ui.py` |
| Get answers and metrics in the terminal | `python agent/text_to_sql_agent.py` |
| See the SQL the AI writes | `python agent/text_to_sql.py` |
| Re-run the accuracy and safety tests | `python evaluation/eval_suite.py` |
 
To ask your own questions in the terminal, edit the `sample_questions` list at the bottom of either `agent/` script.
 
---
 
## 🧭 Where to Look
 
| If you want to... | Start with |
|---|---|
| See it working | The screenshots above, or `app/app_ui.py` |
| See what the raw input looks like | Any file in `sample data/` (one patient's full history per file) |
| Understand the data pipeline | `template.yaml` and `lambdas/app.py` |
| See how the data is cleaned | `sql/02_create_views.sql` |
| See how questions become SQL | `agent/text_to_sql_agent.py` |
| See how it was tested | `evaluation/eval_suite.py` and `evaluation/eval_results.json` |
 
---
 
## 📁 Repository Structure
 
```text
fhir-lakehouse-ingest/
├── template.yaml              # AWS infrastructure (S3, Lambda, DynamoDB, Bedrock Guardrail)
├── samconfig.toml             # Deployment settings
├── requirements.txt
│
├── lambdas/                   # Cloud functions deployed to AWS
│   ├── etl_parser.py          #   Converts uploaded FHIR files into Parquet tables
│   └── query_handler.py       #   Cloud API for questions, with Bedrock Guardrails
│
├── sql/                       # Run once in Athena
│   ├── 01_create_tables.sql   #   Tables over the Parquet data
│   └── 02_create_views.sql    #   The 3 clean clinical views
│
├── agent/                     # Question → SQL → answer
│   ├── text_to_sql.py         #   Shows the SQL and raw results
│   └── text_to_sql_agent.py   #   Plain-English answer + performance metrics
│
├── app/
│   └── app_ui.py              # Streamlit chat app
│
├── evaluation/
│   ├── eval_suite.py          # Automated accuracy & safety tests
│   └── eval_results.json      # Latest test results
│
├── sample data/               # 5 synthetic Synthea patient files (FHIR R4 JSON) to try the pipeline
│
└── docs/                      # Screenshots used in this README
    ├── chatbot demo output/
    ├── sql query output/
    └── agent summary output/
```
