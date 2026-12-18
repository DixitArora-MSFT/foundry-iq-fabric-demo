"""Prepare corrected synthetic HR copies and aligned knowledge/Fabric assets."""

import argparse
import csv
import hashlib
import json
import re
import shutil
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

import build_support_semantic_model as common


ROOT = common.ROOT
SOURCE = ROOT / "data" / "fabric-hr"
OUTPUT_DIR = ROOT / "data" / "fabric-hr"
VERSION = "HR-DEMO-2026-10-15-v1"
MODEL_NAME = "Employee Analytics Semantic Model"
WORKSPACE_NAME = "Foundry IQ HR Semantic POC"
LAKEHOUSE_NAME = "EnterpriseHRLakehouse"
NOTEBOOK_NAME = "LoadCorrectedHR"
AGENT_NAME = "Employee Analytics Data Agent"
GROUP_COLUMN = "Departments[business_function]"
QUESTION = "Using only the HR semantic model, return Employee Count, Active Employees and High Risk Employees with their exact measure names."
LAKEHOUSE_QUESTION = "Using only the HR Lakehouse SQL tables, return Employee Count, Active Employees and High Risk Employees with those exact names."
CURATED = {
    "locations": "Locations", "employees": "Employees", "positions": "Positions",
    "departments": "Departments", "performance_reviews": "PerformanceReviews",
    "survey_responses": "SurveyResponses", "learning_enrollments": "LearningEnrollments",
    "attrition_risk_scores": "AttritionRiskScores", "employee_skills": "EmployeeSkills",
    "learning_courses": "LearningCourses",
}
COUNTRIES = {
    "United States": ("US", "USD"), "India": ("IN", "INR"),
    "United Kingdom": ("GB", "GBP"), "Germany": ("DE", "EUR"),
    "France": ("FR", "EUR"), "Canada": ("CA", "CAD"), "Australia": ("AU", "AUD"),
    "Singapore": ("SG", "SGD"), "Japan": ("JP", "JPY"), "Brazil": ("BR", "BRL"),
    "Netherlands": ("NL", "EUR"), "Spain": ("ES", "EUR"),
}
MEASURES = [
    ("Employee Count", "DISTINCTCOUNT('Employees'[employee_id])", "#,0", "All employees in the supplied fictional fixture."),
    ("Active Employees", "CALCULATE([Employee Count], 'Employees'[employment_status] = \"Active\")", "#,0", "Active status only; On Leave is separate."),
    ("Terminated Employees", "CALCULATE([Employee Count], 'Employees'[employment_status] = \"Terminated\")", "#,0", "Supplied status, not a period attrition rate."),
    ("High Risk Employees", "CALCULATE(DISTINCTCOUNT('AttritionRiskScores'[employee_id]), 'AttritionRiskScores'[risk_probability] >= 0.6)", "#,0", "Synthetic scores at least 0.6, including High and Critical; not validated predictions."),
    ("High Risk %", "DIVIDE([High Risk Employees], [Employee Count])", "0.0%", "All supplied employees are the denominator."),
    ("Average Engagement Score", "AVERAGE('SurveyResponses'[engagement_score])", "0.00", "Average supplied survey score on a 0-100 scale, not response rate."),
    ("Survey Responses", "COUNTROWS('SurveyResponses')", "#,0", "Recorded response rows."),
    ("Reviewed Employees", "CALCULATE(DISTINCTCOUNT('PerformanceReviews'[employee_id]), 'PerformanceReviews'[review_status] = \"Completed\")", "#,0", "Employees with a completed recorded review."),
    ("Average Performance Rating", "CALCULATE(AVERAGE('PerformanceReviews'[overall_rating]), 'PerformanceReviews'[review_status] = \"Completed\")", "0.00", "Only completed reviews; synthetic ratings on a 1-5 scale."),
    ("Learning Enrollments", "COUNTROWS('LearningEnrollments')", "#,0", "All supplied enrollment records, including withdrawn."),
    ("Completed Learning Enrollments", "CALCULATE([Learning Enrollments], 'LearningEnrollments'[enrollment_status] = \"Completed\")", "#,0", "Completed status only."),
    ("Learning Completion %", "DIVIDE([Completed Learning Enrollments], [Learning Enrollments])", "0.0%", "Completed rows divided by all recorded enrollments."),
    ("Recorded Skills", "COUNTROWS('EmployeeSkills')", "#,0", "Skill records, not a complete employee skills inventory."),
    ("Active FTE", "SUMX(FILTER('Employees', 'Employees'[employment_status] = \"Active\"), RELATED('Positions'[fte]))", "0.00", "FTE for supplied Active employees only."),
]
RELATIONSHIPS = [
    ("Positions", "department_id", "Departments", "department_id"),
    ("Employees", "position_id", "Positions", "position_id"),
    ("Employees", "location_id", "Locations", "location_id"),
    *[(name, "employee_id", "Employees", "employee_id") for name in
      ("PerformanceReviews", "SurveyResponses", "LearningEnrollments", "AttritionRiskScores", "EmployeeSkills")],
    ("LearningEnrollments", "learning_course_id", "LearningCourses", "learning_course_id"),
]
VALIDATION_DAX = "EVALUATE ROW(" + ", ".join(f'"{name}", [{name}]' for name, *_ in MEASURES) + ")"
VALIDATION_SERVICE_DAX = (
    "EVALUATE SUMMARIZECOLUMNS('Departments'[business_function], "
    '"Employee Count", [Employee Count], "Active Employees", [Active Employees], '
    '"High Risk Employees", [High Risk Employees])'
)
TABLES = {}
ALL_SCHEMAS = {}
CORRECTIONS = Counter()
PROVENANCE = {}
VALIDATION_SQL = """SELECT
 (SELECT COUNT(DISTINCT employee_id) FROM employees) AS [Employee Count],
 (SELECT COUNT(DISTINCT employee_id) FROM employees WHERE employment_status = 'Active') AS [Active Employees],
 (SELECT COUNT(DISTINCT employee_id) FROM employees WHERE employment_status = 'Terminated') AS [Terminated Employees],
 (SELECT COUNT(DISTINCT employee_id) FROM attrition_risk_scores WHERE risk_probability >= 0.6) AS [High Risk Employees],
 1.0 * (SELECT COUNT(DISTINCT employee_id) FROM attrition_risk_scores WHERE risk_probability >= 0.6) / (SELECT COUNT(DISTINCT employee_id) FROM employees) AS [High Risk %],
 (SELECT AVG(engagement_score) FROM survey_responses) AS [Average Engagement Score],
 (SELECT COUNT(*) FROM survey_responses) AS [Survey Responses],
 (SELECT COUNT(DISTINCT employee_id) FROM performance_reviews WHERE review_status = 'Completed') AS [Reviewed Employees],
 (SELECT AVG(overall_rating) FROM performance_reviews WHERE review_status = 'Completed') AS [Average Performance Rating],
 (SELECT COUNT(*) FROM learning_enrollments) AS [Learning Enrollments],
 (SELECT COUNT(*) FROM learning_enrollments WHERE enrollment_status = 'Completed') AS [Completed Learning Enrollments],
 1.0 * (SELECT COUNT(*) FROM learning_enrollments WHERE enrollment_status = 'Completed') / (SELECT COUNT(*) FROM learning_enrollments) AS [Learning Completion %],
 (SELECT COUNT(*) FROM employee_skills) AS [Recorded Skills],
 (SELECT SUM(p.fte) FROM employees e JOIN positions p ON e.position_id = p.position_id WHERE e.employment_status = 'Active') AS [Active FTE]"""
VALIDATION_GROUP_SQL = """SELECT d.business_function,
 COUNT(DISTINCT e.employee_id) AS [Employee Count],
 COUNT(DISTINCT CASE WHEN e.employment_status = 'Active' THEN e.employee_id END) AS [Active Employees],
 COUNT(DISTINCT CASE WHEN r.risk_probability >= 0.6 THEN e.employee_id END) AS [High Risk Employees]
FROM employees e
JOIN positions p ON e.position_id = p.position_id
JOIN departments d ON p.department_id = d.department_id
LEFT JOIN attrition_risk_scores r ON e.employee_id = r.employee_id
GROUP BY d.business_function"""


def read_schema(source):
    if (source / "schemas.json").is_file():
        schemas = json.loads((source / "schemas.json").read_text(encoding="utf-8"))
        foreign = json.loads((source / "foreign-keys.json").read_text(encoding="utf-8"))
        if len(schemas) != 50 or not foreign:
            raise ValueError("Expected the reviewed 50-table HR schema and foreign keys.")
        for table, column, target, target_column in foreign:
            if (table not in schemas or target not in schemas
                    or column not in {field[0] for field in schemas[table]}
                    or target_column not in {field[0] for field in schemas[target]}):
                raise ValueError("HR foreign-key metadata does not match the table schema.")
        return schemas, foreign
    text = (source / "schema.sql").read_text(encoding="utf-8")
    blocks = dict(re.findall(r"CREATE TABLE hr\.(\w+) \(\n(.*?)\n\);", text, re.S))
    schemas = {}
    for name, block in blocks.items():
        schemas[name] = re.findall(
            r"^    \[(\w+)\] (INT|DATE|BIT|DECIMAL\(\d+,\d+\)|NVARCHAR\(\d+\)) (NOT NULL|NULL)",
            block, re.M,
        )
    if len(schemas) != 50:
        raise ValueError("Expected the reviewed 50-table HR schema.")
    foreign = re.findall(
        r"ALTER TABLE hr\.(\w+) WITH CHECK ADD CONSTRAINT \[[^\]]+\]\s+"
        r"FOREIGN KEY \(\[(\w+)\]\) REFERENCES hr\.(\w+) \(\[(\w+)\]\)", text,
    )
    return schemas, foreign


def model_type(column, sql_type):
    if column in {"fte", "fte_count", "average_tenure_years", "duration_days", "remote_days_per_week"}:
        return "double"
    return {"INT": "int64", "DATE": "dateTime", "BIT": "boolean"}.get(
        sql_type, "double" if sql_type.startswith("DECIMAL") else "string",
    )


def set_value(row, column, value, reason):
    if row[column] != value:
        row[column] = value
        CORRECTIONS[reason] += 1


def build_dataset(source=None):
    global ALL_SCHEMAS, TABLES, CORRECTIONS, PROVENANCE
    source = source or SOURCE
    ALL_SCHEMAS, foreign = read_schema(source)
    TABLES = {
        physical: (name, [(column, model_type(column, kind)) for column, kind, _ in ALL_SCHEMAS[physical]])
        for physical, name in CURATED.items()
    }
    CORRECTIONS = Counter()
    data = {}
    PROVENANCE = {}
    for name, fields in ALL_SCHEMAS.items():
        path = source / "csv" / f"{name}.csv"
        PROVENANCE[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != [column for column, _, _ in fields]:
                raise ValueError(f"{name}: unexpected CSV header")
            data[name] = list(reader)
        if len(data[name]) != 5000:
            raise ValueError(f"{name}: expected 5,000 rows")
    row_countries = {}
    for row in data["legal_entities"]:
        matches = [codes for country, codes in COUNTRIES.items() if row["entity_name"].startswith(country + " Operations ")]
        if len(matches) != 1:
            raise ValueError("Cannot safely reconstruct the fictional country/currency mapping.")
        row_countries[row["legal_entity_id"]] = matches[0]
    for name, rows in data.items():
        key = ALL_SCHEMAS[name][0][0]
        for row in rows:
            country, currency = row_countries[row[key]]
            if "country_code" in row:
                set_value(row, "country_code", country, "country_codes")
            if "currency_code" in row:
                set_value(row, "currency_code", currency, "currency_codes")
    employees = {row["employee_id"]: row for row in data["employees"]}
    locations = {row["location_id"]: row for row in data["locations"]}
    currency_by_country = dict(COUNTRIES.values())
    for name in ("compensation_history", "payroll_results"):
        for row in data[name]:
            employee = employees[row["employee_id"]]
            currency = currency_by_country[locations[employee["location_id"]]["country_code"]]
            set_value(row, "currency_code", currency, "employee_currency_alignment")
    pairs = [
        ("leave_requests", "start_date", "end_date"), ("payroll_results", "pay_period_start", "pay_period_end"),
        ("performance_cycles", "start_date", "end_date"), ("work_schedules", "effective_start_date", "effective_end_date"),
        ("engagement_surveys", "launch_date", "close_date"), ("learning_enrollments", "enrollment_date", "completion_date"),
        ("development_plans", "start_date", "target_date"), ("employee_relations_cases", "opened_date", "closed_date"),
        ("grievances", "submitted_date", "resolution_date"), ("offers", "offer_date", "proposed_start_date"),
        ("one_on_one_meetings", "meeting_date", "next_meeting_date"), ("hr_actions", "created_date", "completed_date"),
        ("recruitment_requisitions", "opened_date", "target_hire_date"),
    ]
    for name, start, end in pairs:
        for row in data[name]:
            if row[end] and row[end] < row[start]:
                set_value(row, end, row[start], f"{name}_date_order")
    for row in data["leave_requests"]:
        duration = (date.fromisoformat(row["end_date"]) - date.fromisoformat(row["start_date"])).days + 1
        set_value(row, "duration_days", str(duration), "leave_duration_calendar_days")
    applications = {row["job_application_id"]: row for row in data["job_applications"]}
    for row in data["offers"]:
        linked = applications[row["job_application_id"]]
        for column in ("candidate_id", "requisition_id"):
            set_value(row, column, linked[column], "offer_application_links")
    for row in data["payroll_results"]:
        gross = Decimal(row["base_pay"]) + Decimal(row["variable_pay"])
        net = gross - Decimal(row["deductions"]) - Decimal(row["tax_withheld"])
        set_value(row, "gross_pay", str(gross.quantize(Decimal(".01"))), "payroll_arithmetic")
        set_value(row, "net_pay", str(net.quantize(Decimal(".01"))), "payroll_arithmetic")
    for row in data["workforce_plans"]:
        target = int(row["current_headcount"]) + int(row["planned_hires"]) - int(row["planned_exits"])
        set_value(row, "target_headcount", str(target), "workforce_arithmetic")
    for row in data["learning_enrollments"]:
        completed = row["enrollment_status"] == "Completed"
        set_value(row, "completion_date", (row["completion_date"] or row["enrollment_date"]) if completed else "", "learning_completion_status")
        set_value(row, "completion_pct", "100.00" if completed else row["completion_pct"], "learning_completion_status")
    for name, rows in data.items():
        for row in rows:
            for column, kind, nullable in ALL_SCHEMAS[name]:
                value = row[column]
                if not value:
                    if nullable != "NULL":
                        raise ValueError(f"{name}.{column}: required value is missing")
                    row[column] = None
                elif model_type(column, kind) == "int64":
                    row[column] = int(value)
                elif model_type(column, kind) == "double":
                    row[column] = float(value)
                elif kind == "BIT":
                    if value not in {"0", "1"}:
                        raise ValueError(f"{name}.{column}: invalid bit")
                    row[column] = value == "1"
                elif kind == "DATE":
                    date.fromisoformat(value)
    validate_dataset(data, foreign, pairs)
    return data


def validate_dataset(data, foreign=None, pairs=None):
    if foreign is None:
        _, foreign = read_schema(SOURCE)
    keys = {name: {row[ALL_SCHEMAS[name][0][0]] for row in rows} for name, rows in data.items()}
    for name, rows in data.items():
        if len(rows) != 5000 or len(keys[name]) != 5000:
            raise ValueError(f"{name}: wrong count or duplicate keys")
        for row in rows:
            for field in ("country_code", "currency_code"):
                if field in row and not re.fullmatch(r"[A-Z]{2}" if field == "country_code" else r"[A-Z]{3}", row[field]):
                    raise ValueError(f"{name}: invalid {field}")
    for name, column, target, _ in foreign:
        if any(row[column] is not None and row[column] not in keys[target] for row in data[name]):
            raise ValueError(f"{name}: orphaned foreign key {column}")
    for name, start, end in pairs or []:
        if any(row[end] and row[end] < row[start] for row in data[name]):
            raise ValueError(f"{name}: reversed dates")
    applications = {row["job_application_id"]: row for row in data["job_applications"]}
    for row in data["offers"]:
        if any(row[column] != applications[row["job_application_id"]][column] for column in ("candidate_id", "requisition_id")):
            raise ValueError("Offer/application links are inconsistent")
    for row in data["payroll_results"]:
        if abs(row["gross_pay"] - row["base_pay"] - row["variable_pay"]) > .011 or abs(
            row["net_pay"] - row["gross_pay"] + row["deductions"] + row["tax_withheld"]
        ) > .011:
            raise ValueError("Payroll arithmetic does not reconcile")


def expected_metrics(data):
    employees = data["employees"]
    completed_reviews = [row for row in data["performance_reviews"] if row["review_status"] == "Completed"]
    learning = data["learning_enrollments"]
    positions = {row["position_id"]: row for row in data["positions"]}
    active = [row for row in employees if row["employment_status"] == "Active"]
    high_risk = {row["employee_id"] for row in data["attrition_risk_scores"] if row["risk_probability"] >= .6}
    completed = sum(row["enrollment_status"] == "Completed" for row in learning)
    return {
        "Employee Count": len(employees), "Active Employees": len(active),
        "Terminated Employees": sum(row["employment_status"] == "Terminated" for row in employees),
        "High Risk Employees": len(high_risk), "High Risk %": len(high_risk) / len(employees),
        "Average Engagement Score": sum(row["engagement_score"] for row in data["survey_responses"]) / len(data["survey_responses"]),
        "Survey Responses": len(data["survey_responses"]),
        "Reviewed Employees": len({row["employee_id"] for row in completed_reviews}),
        "Average Performance Rating": sum(row["overall_rating"] for row in completed_reviews) / len(completed_reviews),
        "Learning Enrollments": len(learning), "Completed Learning Enrollments": completed,
        "Learning Completion %": completed / len(learning), "Recorded Skills": len(data["employee_skills"]),
        "Active FTE": sum(positions[row["position_id"]]["fte"] for row in active),
    }


def expected_service_metrics(data):
    departments = {row["department_id"]: row for row in data["departments"]}
    positions = {row["position_id"]: row for row in data["positions"]}
    high = {row["employee_id"] for row in data["attrition_risk_scores"] if row["risk_probability"] >= .6}
    groups = {}
    for row in data["employees"]:
        function = departments[positions[row["position_id"]]["department_id"]]["business_function"]
        group = groups.setdefault(function, {"Employee Count": 0, "Active Employees": 0, "High Risk Employees": 0})
        group["Employee Count"] += 1
        group["Active Employees"] += row["employment_status"] == "Active"
        group["High Risk Employees"] += row["employee_id"] in high
    return groups


def semantic_payload(server, database):
    return {"displayName": MODEL_NAME, "definition": {"format": "TMSL", "parts": [
        common.definition_part("model.bim", common.model_definition(
            server, database, table_definitions=TABLES, measure_definitions=MEASURES,
            relationship_definitions=RELATIONSHIPS, version=VERSION,
            expression_name="HRLakehouse", display_folder="HR KPIs",
        )),
        common.definition_part("definition.pbism", common.PBISM),
    ]}}


def notebook_definition(data, workspace, lakehouse, *, validate_sql=False):
    schemas = {
        name: [(column, model_type(column, kind), nullable == "NULL") for column, kind, nullable in fields]
        for name, fields in ALL_SCHEMAS.items()
    }
    code = f"""import json
from functools import reduce
from operator import or_
from pyspark.sql import functions as F
from pyspark.sql.types import StructType, StructField, StringType
spark.conf.set("spark.sql.session.timeZone", "UTC")
schemas = json.loads({json.dumps(schemas)!r})
base = "abfss://{workspace}@onelake.dfs.fabric.microsoft.com/{lakehouse}/"
for table, fields in schemas.items():
    schema = StructType([StructField(name, StringType(), True) for name, _, _ in fields])
    raw = spark.read.option("header", "true").option("multiLine", "true").option("nullValue", "").schema(schema).csv(base + "Files/hr-fixture/" + table + ".csv")
    expressions = []
    for name, kind, _ in fields:
        column = F.col(name)
        if kind == "boolean":
            column = column.cast("int").cast("boolean")
        else:
            column = column.cast({{"string": "string", "int64": "long", "double": "double", "dateTime": "timestamp"}}[kind])
        expressions.append(column.alias(name))
    frame = raw.select(*expressions)
    required = [F.col(name).isNull() for name, _, nullable in fields if not nullable]
    if frame.filter(reduce(or_, required)).limit(1).count():
        raise RuntimeError(table + ": required field missing or failed conversion")
    if frame.count() != 5000:
        raise RuntimeError(table + ": expected 5000 rows")
    path = base + "Tables/" + table
    frame.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(path)
    if spark.read.format("delta").load(path).count() != 5000:
        raise RuntimeError(table + ": persisted row count mismatch")
    print(table + ": verified 5000 rows")
"""
    if validate_sql:
        code += f"""
import math
for table in {list(CURATED)!r}:
    spark.read.format("delta").load(base + "Tables/" + table).createOrReplaceTempView(table)
expected = json.loads({json.dumps(expected_metrics(data))!r})
actual = spark.sql({VALIDATION_SQL.replace("[", "`").replace("]", "`")!r}).collect()
if len(actual) != 1:
    raise RuntimeError("HR SQL summary returned the wrong row count")
actual = actual[0].asDict()
if set(actual) != set(expected):
    raise RuntimeError("HR SQL summary returned unexpected metrics")
for name, value in expected.items():
    if actual[name] is None or not math.isclose(float(actual[name]), value, rel_tol=1e-7, abs_tol=1e-6):
        raise RuntimeError("HR SQL metric mismatch: " + name)
groups = json.loads({json.dumps(expected_service_metrics(data))!r})
rows = spark.sql({VALIDATION_GROUP_SQL.replace("[", "`").replace("]", "`")!r}).collect()
seen = set()
for row in rows:
    values = row.asDict()
    name = values.pop("business_function")
    if name not in groups or name in seen or values != groups[name]:
        raise RuntimeError("HR SQL business-function mismatch: " + str(name))
    seen.add(name)
if seen != set(groups):
    raise RuntimeError("HR SQL business functions missing")
print("Verified 14 HR SQL metrics and all business-function counts against persisted Delta tables.")
"""
    return {"nbformat": 4, "nbformat_minor": 5,
            "metadata": {"language_info": {"name": "python"}, "kernel_info": {"name": "synapse_pyspark"}},
            "cells": [{"id": "hr-load", "cell_type": "code", "metadata": {},
                       "execution_count": None, "outputs": [], "source": code.splitlines(keepends=True)}]}


def data_agent_payload(workspace, model):
    instructions = (
        f"Use only {MODEL_NAME}, dataset {VERSION}. All people and records are fictional. "
        "Use the named measures and their denominators. This fixture is not a longitudinal HR history. "
        "High/Critical risk scores are synthetic flags, not validated predictions or observed departures. "
        "Do not recommend adverse employment decisions or infer protected characteristics. "
        "Do not compute historical attrition rates or standard eNPS from this fixture. "
        "Never send employee data to web tools. No salary/payroll/grievance fields are in this model. "
        "Model/workspace permissions are required; these instructions are not access controls. "
        "Return evidence with table/measure names. Do not claim actions were executed."
    )
    schema = "https://developer.microsoft.com/json-schemas/fabric/item/dataAgent/definition"
    elements = []
    for _, (name, columns) in TABLES.items():
        children = [{"id": common.lineage(f"{name}/{column}", VERSION), "display_name": column,
                     "type": "semantic_model.column", "data_type": kind, "is_selected": True}
                    for column, kind in columns]
        if name == "Employees":
            children += [{"id": common.lineage(f"measure/{measure}", VERSION), "display_name": measure,
                          "type": "semantic_model.measure", "is_selected": True}
                         for measure, *_ in MEASURES]
        elements.append({"id": common.lineage(name, VERSION), "display_name": name,
                         "type": "semantic_model.table", "is_selected": True, "children": children})
    parts = [common.definition_part("Files/Config/data_agent.json", {"$schema": f"{schema}/dataAgent/2.1.0/schema.json"})]
    for stage in ("draft", "published"):
        prefix = f"Files/Config/{stage}/semantic_model-EmployeeAnalytics"
        parts += [
            common.definition_part(f"{prefix}/datasource.json", {
                "$schema": f"{schema}/dataSource/1.0.0/schema.json", "artifactId": model,
                "workspaceId": workspace, "displayName": MODEL_NAME, "type": "semantic_model",
                "dataSourceInstructions": instructions, "elements": elements,
            }),
            common.definition_part(f"{prefix}/fewshots.json", {
                "$schema": f"{schema}/fewShots/1.0.0/schema.json", "fewShots": [
                    {"id": common.lineage("hr-summary", VERSION), "question": QUESTION, "query": VALIDATION_DAX},
                    {"id": common.lineage("hr-functions", VERSION), "question": "Compare employee counts and synthetic risk flags by business function.", "query": VALIDATION_SERVICE_DAX},
                ],
            }),
            common.definition_part(f"Files/Config/{stage}/stage_config.json", {
                "$schema": f"{schema}/stageConfiguration/1.0.0/schema.json", "aiInstructions": instructions,
            }),
        ]
    parts.append(common.definition_part("Files/Config/publish_info.json", {
        "$schema": f"{schema}/publishInfo/1.0.0/schema.json",
        "description": "Fictional employee counts, engagement, performance, learning and synthetic risk flags.",
    }))
    return {"displayName": AGENT_NAME, "definition": {"parts": parts}}


def lakehouse_agent_payload(workspace, lakehouse):
    instructions = (
        f"Query only the selected tables in {LAKEHOUSE_NAME}, fixture {VERSION}, using read-only T-SQL. "
        "All people and records are fictional. Use the few-shot SQL metric definitions and denominators. "
        "Active means employment_status='Active'; On Leave is not Active. High Risk means "
        "risk_probability>=0.6, including High and Critical; count DISTINCT employee_id. "
        "Join employees.position_id to positions.position_id, then positions.department_id to "
        "departments.department_id for business_function. Facts join to employees by employee_id. "
        "Filter reviews to Completed for reviewed employees and average rating. Learning completion "
        "is Completed enrollments divided by ALL recorded enrollments, including Withdrawn. "
        "Engagement is average engagement_score (0-100), not standard eNPS. "
        "High/Critical scores are synthetic flags, not validated predictions or observed departures. "
        "This is not a longitudinal HR history: do not compute historical attrition, causal explanations "
        "or cross-currency financial totals. Do not recommend adverse employment decisions or infer "
        "protected characteristics. Never send employee data to web tools. "
        "Salary/payroll/grievance tables are not selected, but selection and instructions are not "
        "access controls; underlying workspace/item permissions are still required. "
        "Return metric names, definitions and queried table evidence. Do not claim actions were executed."
    )
    schema = "https://developer.microsoft.com/json-schemas/fabric/item/dataAgent/definition"
    tables = []
    for physical in CURATED:
        columns = [
            {"id": common.lineage(f"lakehouse/{physical}/{column}", VERSION),
             "display_name": column, "type": "lakehouse_tables.column",
             "data_type": kind, "is_selected": True}
            for column, kind, _ in ALL_SCHEMAS[physical]
        ]
        tables.append({
            "id": common.lineage(f"lakehouse/{physical}", VERSION),
            "display_name": physical, "type": "lakehouse_tables.table",
            "is_selected": True, "children": columns,
        })
    elements = [{
        "id": common.lineage("lakehouse/dbo", VERSION), "display_name": "dbo",
        "type": "lakehouse_tables.schema", "is_selected": True, "children": tables,
    }]
    parts = [common.definition_part("Files/Config/data_agent.json", {
        "$schema": f"{schema}/dataAgent/2.1.0/schema.json",
    })]
    for stage in ("draft", "published"):
        prefix = f"Files/Config/{stage}/lakehouse-{LAKEHOUSE_NAME}"
        parts += [
            common.definition_part(f"{prefix}/datasource.json", {
                "$schema": f"{schema}/dataSource/1.0.0/schema.json",
                "artifactId": lakehouse, "workspaceId": workspace,
                "displayName": LAKEHOUSE_NAME, "type": "lakehouse",
                "dataSourceInstructions": instructions, "elements": elements,
            }),
            common.definition_part(f"{prefix}/fewshots.json", {
                "$schema": f"{schema}/fewShots/1.0.0/schema.json", "fewShots": [
                    {"id": common.lineage("hr-sql-summary", VERSION),
                     "question": "Return all 14 HR metrics with their exact names.", "query": VALIDATION_SQL},
                    {"id": common.lineage("hr-sql-functions", VERSION),
                     "question": "Compare employee counts and synthetic risk flags by business function.",
                     "query": VALIDATION_GROUP_SQL},
                ],
            }),
            common.definition_part(f"Files/Config/{stage}/stage_config.json", {
                "$schema": f"{schema}/stageConfiguration/1.0.0/schema.json",
                "aiInstructions": instructions,
            }),
        ]
    parts.append(common.definition_part("Files/Config/publish_info.json", {
        "$schema": f"{schema}/publishInfo/1.0.0/schema.json",
        "description": "Fictional HR Lakehouse SQL analytics; no Power BI semantic model.",
    }))
    return {"displayName": AGENT_NAME, "definition": {"parts": parts}}


def require_answer(text, data):
    metrics = expected_metrics(data)
    for name in ("Employee Count", "Active Employees", "High Risk Employees"):
        if name.lower() not in text.lower() or not re.search(rf"\b{metrics[name]:,}\b|\b{metrics[name]}\b", text):
            raise RuntimeError(f"HR answer did not return the expected {name}.")


def write_knowledge(data):
    directory = ROOT / "data" / "knowledge"
    archive = ROOT / "data" / "support-archive"
    archive.mkdir(parents=True, exist_ok=True)
    for name in ("architecture.md", "security.md", "use-cases.md"):
        original = directory / name
        if common.VERSION in original.read_text(encoding="utf-8") and not (archive / name).exists():
            shutil.copyfile(original, archive / name)
    metrics = expected_metrics(data)
    state_path = ROOT / ".foundry" / "support-semantic-state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    live = (state.get("datasetVersion") == VERSION and state.get("sourceMode") == "lakehouse"
            and state.get("status") == "fabric-iq-and-browser-chat-validated")
    fabric_path = (
        "The verified Fabric path is corrected CSVs -> 50 Lakehouse Delta tables -> "
        "published Fabric Data Agent querying 10 curated SQL tables -> Foundry IQ -> "
        "Live HR chat using the signed-in user's Search token. The notebook verified "
        "250,000 persisted rows, 14 SQL metrics and 12 business-function groups. "
        "Actual MCP, delegated IQ retrieval and browser answers with Fabric citations succeeded. "
        "No Power BI semantic model or dashboard is used by this route."
        if live else
        "The prepared Fabric path is corrected CSVs -> 50 Lakehouse Delta tables -> "
        "Fabric Data Agent -> Foundry IQ -> chat. Publication and live browser verification "
        "must succeed before claiming that this prepared path works."
    )
    deployment_status = (
        "The published HR Data Agent and IQ source use the dedicated West US 2 F2 workspace. "
        "The old Central India capacity remains paused. Live HR is a separate, independently "
        "queried chat mode using EasyAuth's delegated Search token and managed identity for "
        "service authentication. Existing hosted-agent briefing behavior is unchanged. "
        "Users must sign in again to grant requested Search access. Fabric must be active "
        "for every live query. The dedicated West US 2 capacity is left running until "
        "manually paused; automatic pausing and the deployment spending check are disabled. "
        "A paused capacity cannot answer fresh HR questions. The optional 10-table Power BI "
        "semantic model remains local-only and still requires Pro/PPU for publication."
        if live else
        "Fabric publication and delegated browser authentication remain prerequisites. "
        "Do not present prepared assets as working live retrieval. The optional Power BI "
        "semantic model requires an enabled Pro/PPU publishing entitlement."
    )
    inventory = "\n".join(f"| {name} | 5,000 | {'Yes' if name in CURATED else 'No'} |" for name in ALL_SCHEMAS)
    architecture = f"""# Fictional HR analytics demo architecture

Dataset version: {VERSION}. All employees, candidates and HR records are fictional.

## Data and architecture

The supplied SuccessFactors-inspired CSV fixture contains 50 tables, 250,000 rows and 5,000 employee master records. It is not a live SAP or HR-system connection.

The three uploaded private files explain the data, definitions and demonstration rules. Foundry IQ retrieves them through enterprise-documents. Microsoft Learn and live-web remain separate sources for public guidance; employee content must not be sent to them.

{fabric_path}

## Employee analytics model

The 10 model tables are {", ".join(CURATED)}. Departments filter Positions, Positions filter Employees, and Locations filter Employees. Employees filter reviews, surveys, enrollments, synthetic risk scores and skills. Courses filter enrollments. Relationships are many-to-one with one-direction filtering. Manager self-links and overlapping location paths are intentionally not active relationships.

The remaining 40 Lakehouse tables are not exposed through this focused model. Salary, payroll and confidential employee-relations cases are excluded from its analytical surface. That exclusion and agent instructions are not security controls on the Lakehouse itself.

## Table inventory

| Lakehouse table | Records | In focused semantic model |
|---|---:|---|
{inventory}

## Deployment and authentication status

{deployment_status}
"""
    security = f"""# Fictional HR analytics definitions and demo safeguards

Dataset version: {VERSION}. This is fictional demo data, not real employee information or an organization's approved HR policy.

## Interpretation

Use Employee Count for distinct employee_id records. Active Employees includes status Active only, not On Leave or Terminated. Terminated Employees is a supplied status count, not a time-period attrition rate. Active FTE sums linked position FTE for Active employees.

High Risk Employees counts distinct employee_id values whose supplied risk_probability is at least 0.60, including High and Critical flags. High Risk % divides that count by all recorded employees. These scores are deterministic synthetic flags, not trained or validated predictions. They do not prove anyone intends to leave and must not drive adverse employment decisions.

Average Engagement Score averages recorded engagement_score values on a 0-100 scale. Survey Responses counts records; it is not a response rate. Average Performance Rating uses only Completed reviews and their 1-5 ratings. Reviewed Employees is the distinct completed-review employee count.

Learning Completion % is Completed enrollment rows divided by all enrollment rows, including withdrawn records. Recorded Skills is a record count, not a complete employee skills inventory. The supplied enps_score values are an index from -100 to 100, not individual 0-10 responses; standard eNPS must not be calculated from them.

## Proposed demonstration access rules

For a leadership demonstration, prefer aggregated answers and synthetic employee IDs rather than names, emails or dates of birth. Only explicitly authorized HR users should see employee-level details. Compensation, payroll, grievances and employee-relations information require separate restricted access if added later.

These are proposed demo rules, not enacted security policies. Enforce real access with Entra identities, workspace/item permissions and tested row/object-level security where required. This model does not implement RLS/OLS, and tenant-only chat sign-in does not establish per-employee authorization.

Never send employee records or employee-specific questions to public web/search tools. Use generic public queries for documentation. Do not infer protected characteristics or causal explanations from synthetic scores. Do not claim an HR action, promotion, pay change, termination or retention intervention was performed.

## Data quality and limits

The local copy repairs country/currency placeholders, recorded date ordering, offer/application references, leave calendar durations, payroll arithmetic, workforce-plan arithmetic and learning completion-state consistency. Original Downloads files remain unchanged. quality-report.json records correction counts and source hashes.

This is a demo fixture, not a fully reconciled HR ledger. Each supplied employee-linked fact table generally has one record per employee rather than a complete event history. There are 5,000 rows even in organization lookup tables. Statuses, exit interviews, headcount snapshots and historical events do not form a validated point-in-time workforce history. Do not calculate historical attrition or financial business impacts from it.

Never sum multiple currencies together without approved conversion rates and a stated period. Source DATE fields are dates, not observed timezone-aware timestamps; Fabric uses midnight UTC solely for date serialization. The fixture version is 15 October 2026, not a claim that every record describes that day's workforce.
"""
    values = "\n".join(f"| {name} | {value:,.4f} |" if isinstance(value, float)
                       else f"| {name} | {value:,} |" for name, value in metrics.items())
    groups = "\n".join(f"| {name} | {row['Employee Count']} | {row['Active Employees']} | {row['High Risk Employees']} |"
                       for name, row in sorted(expected_service_metrics(data).items()))
    cases = f"""# Fictional HR analytics facts and demonstration questions

Dataset version: {VERSION}. All people and records are fictional. These figures are computed locally from the corrected supplied CSV fixture; they are not results from a deployed Fabric model.

## Recorded dataset totals

50 CSV tables contain 5,000 records each, totaling 250,000 records. There are 5,000 distinct employee master IDs. Candidates are separate recruitment records, not additional employees.

## Employee measures

| Measure | Locally computed value |
|---|---:|
{values}

Ratios are stored as fractions: multiply High Risk % and Learning Completion % by 100 when displaying percentages. Definitions and denominators are in security.md.

## Employee counts by business function

Join Employees.position_id -> Positions.position_id -> Departments.department_id. Risk flags join through employee_id; they are not observed departures.

| Business function | Employee Count | Active Employees | High Risk Employees |
|---|---:|---:|---:|
{groups}

## Questions for the private-file demonstration

- How many employee records are supplied, how many have Active status, and what is the synthetic high-risk count? Cite the HR files and definitions.
- Compare employee counts and synthetic risk flags across business functions. Explain why this does not establish an actual attrition rate.
- Summarize engagement, completed performance reviews and learning completion, showing each denominator.
- Which HR topics require restricted access before adding employee-level answers?
- Can this data prove someone will leave or justify an employment decision? No: it contains fictional flags, not validated predictions.

## Fabric demonstration

{fabric_path}

Use live Fabric for numerical queries only while capacity is active, and cite table/query evidence; use these files for definitions and demonstration rules. Do not invent complete employment histories, current real employee details, financial losses, causal explanations or executed HR actions. Public Microsoft Learn/Web IQ queries must remain generic and contain no employee data. Work IQ is not integrated.
"""
    for name, content in (("architecture.md", architecture), ("security.md", security), ("use-cases.md", cases)):
        (directory / name).write_text(content, encoding="utf-8")


def write_artifacts(output=OUTPUT_DIR, source=None, *, update_knowledge=False):
    data = build_dataset(source)
    output.mkdir(parents=True, exist_ok=True)
    csv_dir = output / "csv"
    csv_dir.mkdir(exist_ok=True)
    for name, rows in data.items():
        with (csv_dir / f"{name}.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=[column for column, *_ in ALL_SCHEMAS[name]])
            writer.writeheader()
            writer.writerows({key: int(value) if type(value) is bool else value for key, value in row.items()} for row in rows)
    artifacts = {
        "manifest.json": {"datasetVersion": VERSION, "status": "prepared-locally-not-deployed",
                          "tableRows": {name: len(rows) for name, rows in data.items()},
                          "modelTables": list(CURATED), "measureNames": [name for name, *_ in MEASURES]},
        "quality-report.json": {"datasetVersion": VERSION, "sourceSha256": PROVENANCE,
                               "correctedCellsByRule": dict(CORRECTIONS),
                               "limitations": "Synthetic fixture, not a reconciled longitudinal HR ledger; no historical attrition or standard eNPS."},
        "schemas.json": ALL_SCHEMAS, "expected-metrics.json": expected_metrics(data),
        "expected-service-metrics.json": expected_service_metrics(data),
        "semantic-model.payload.template.json": semantic_payload("${SQL_ENDPOINT_SERVER}", "${SQL_DATABASE_NAME}"),
        "data-agent.payload.template.json": data_agent_payload("${WORKSPACE_ID}", "${SEMANTIC_MODEL_ID}"),
        "lakehouse-data-agent.payload.template.json": lakehouse_agent_payload("${WORKSPACE_ID}", "${LAKEHOUSE_ID}"),
        "LoadCorrectedHR.ipynb": notebook_definition(data, "${WORKSPACE_ID}", "${LAKEHOUSE_ID}"),
        "LoadAndValidateHR.ipynb": notebook_definition(data, "${WORKSPACE_ID}", "${LAKEHOUSE_ID}", validate_sql=True),
    }
    for name, value in artifacts.items():
        (output / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    (output / "validate-measures.dax").write_text(VALIDATION_DAX + "\n", encoding="utf-8")
    (output / "validate-service-measures.dax").write_text(VALIDATION_SERVICE_DAX + "\n", encoding="utf-8")
    (output / "validate-metrics.sql").write_text(VALIDATION_SQL + "\n", encoding="utf-8")
    (output / "validate-function-metrics.sql").write_text(VALIDATION_GROUP_SQL + "\n", encoding="utf-8")
    if update_knowledge:
        write_knowledge(data)
    print("Prepared 50 corrected HR CSV tables, 10 model tables and 14 measures. No cloud requests were made.")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--update-knowledge", action="store_true")
    args = parser.parse_args()
    write_artifacts(args.output_dir, args.source, update_knowledge=args.update_knowledge)


if __name__ == "__main__":
    main()
