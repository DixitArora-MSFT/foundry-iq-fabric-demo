import argparse
import base64
import csv
import json
import random
import uuid
from datetime import datetime, time, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE_DIR = ROOT / "data" / "support-archive"
OUTPUT_DIR = ROOT / "data" / "fabric-support"
VERSION = "SUPPORT-DEMO-2026-10-14-v1"
IST = timezone(timedelta(hours=5, minutes=30))
SNAPSHOT = datetime(2026, 10, 14, 17, tzinfo=IST)
MODEL_NAME = "Enterprise Support Semantic Model"
PBISM = {
    "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
    "version": "5.0", "settings": {"qnaEnabled": False},
}
TABLES = {
    "support_services": ("Services", [
        ("ServiceCode", "string"), ("ServiceName", "string"),
        ("OwningTeam", "string"), ("Queue", "string"), ("EscalationOwner", "string"),
    ]),
    "support_tickets": ("Tickets", [
        ("TicketID", "string"), ("ServiceCode", "string"), ("Priority", "string"),
        ("CustomerLabel", "string"), ("CreatedAtUTC", "dateTime"),
        ("FirstResponseAtUTC", "dateTime"), ("FinalDeadlineUTC", "dateTime"),
        ("ResolvedAtUTC", "dateTime"), ("SnapshotUTC", "dateTime"),
        ("IsResolved", "boolean"), ("FirstResponseOnTime", "boolean"),
        ("ResolutionOnTime", "boolean"), ("ResolutionHours", "double"),
        ("FinalSLAStatus", "string"), ("MitigationAtRisk", "boolean"),
    ]),
    "support_surveys": ("Surveys", [
        ("SurveyID", "string"), ("TicketID", "string"), ("Score", "int64"),
    ]),
    "support_service_status": ("ServiceStatus", [
        ("ServiceCode", "string"), ("SnapshotUTC", "dateTime"),
        ("Availability", "double"), ("AvailabilityTarget", "double"),
    ]),
}
MEASURES = [
    ("Tickets Opened", "COUNTROWS('Tickets')", "#,0",
     "All tickets opened in the fixed reporting snapshot."),
    ("Resolved Tickets", "CALCULATE([Tickets Opened], 'Tickets'[IsResolved] = TRUE())", "#,0",
     "Tickets resolved by the fixed snapshot."),
    ("Open Tickets", "CALCULATE([Tickets Opened], 'Tickets'[IsResolved] = FALSE())", "#,0",
     "Unresolved tickets at the fixed snapshot, not the current date."),
    ("First Response Compliance %",
     "DIVIDE(CALCULATE([Tickets Opened], 'Tickets'[FirstResponseOnTime] = TRUE()), [Tickets Opened])",
     "0.0%", "On-time acknowledgements divided by all opened tickets."),
    ("Resolution Compliance %",
     "DIVIDE(CALCULATE([Resolved Tickets], 'Tickets'[ResolutionOnTime] = TRUE()), [Resolved Tickets])",
     "0.0%", "On-time final resolutions divided only by resolved tickets."),
    ("Average Resolution Hours",
     "CALCULATE(AVERAGE('Tickets'[ResolutionHours]), 'Tickets'[IsResolved] = TRUE())",
     "0.00", "Elapsed clock hours for resolved synthetic tickets, including nonbusiness hours."),
    ("Overdue Open Tickets",
     "CALCULATE([Open Tickets], 'Tickets'[FinalSLAStatus] = \"Overdue\")", "#,0",
     "Unresolved tickets past their final-resolution deadline at the snapshot."),
    ("Final Resolution At Risk Tickets",
     "CALCULATE([Open Tickets], 'Tickets'[FinalSLAStatus] = \"At risk\")", "#,0",
     "Unresolved tickets at risk of missing the final-resolution deadline."),
    ("Mitigation At Risk Tickets",
     "CALCULATE([Open Tickets], 'Tickets'[MitigationAtRisk] = TRUE())", "#,0",
     "P1 mitigation risk, distinct from final-resolution risk."),
    ("CSAT", "AVERAGE('Surveys'[Score])", "0.0",
     "Average returned survey score on a 1-5 scale; do not average service averages."),
    ("Survey Responses", "COUNTROWS('Surveys')", "#,0",
     "Number of returned surveys, not all resolved tickets."),
    ("Positive Survey %",
     "DIVIDE(CALCULATE([Survey Responses], 'Surveys'[Score] >= 4), [Survey Responses])",
     "0.0%", "Returned surveys scored 4 or 5 divided by all returned surveys."),
    ("Service Availability %", "SELECTEDVALUE('ServiceStatus'[Availability])", "0.00%",
     "Recorded availability in a single-service context; blank when values differ."),
    ("Services Below Availability Target",
     "COUNTROWS(FILTER('ServiceStatus', 'ServiceStatus'[Availability] < 'ServiceStatus'[AvailabilityTarget]))",
     "#,0", "Count of services below their recorded availability target."),
]
VALIDATION_DAX = (
    'EVALUATE ROW("Opened", [Tickets Opened], "Resolved", [Resolved Tickets], '
    '"Open", [Open Tickets], "FirstResponse", [First Response Compliance %], '
    '"Resolution", [Resolution Compliance %], "AverageHours", [Average Resolution Hours], '
    '"Overdue", [Overdue Open Tickets], "FinalRisk", [Final Resolution At Risk Tickets], '
    '"MitigationRisk", [Mitigation At Risk Tickets], "CSAT", [CSAT], '
    '"Surveys", [Survey Responses], "PositiveSurvey", [Positive Survey %], '
    '"AvailabilityMisses", [Services Below Availability Target])'
)
VALIDATION_SERVICE_DAX = (
    "EVALUATE SUMMARIZECOLUMNS('Services'[ServiceName], "
    '"Open", [Open Tickets], "Resolved", [Resolved Tickets], "CSAT", [CSAT], '
    '"Resolution", [Resolution Compliance %], "Availability", [Service Availability %])'
)


def table_rows(filename: str, heading: str) -> list[list[str]]:
    text = (KNOWLEDGE_DIR / filename).read_text(encoding="utf-8")
    if VERSION not in text:
        raise ValueError(f"{filename}: unsupported dataset version")
    marker = f"## {heading}\n"
    if marker not in text:
        raise ValueError(f"{filename}: missing section {heading}")
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in section.splitlines() if line.startswith("|")
    ]
    if len(rows) < 3 or not all(set(cell) <= set("-: ") for cell in rows[1]):
        raise ValueError(f"{filename}: invalid Markdown table in {heading}")
    if any(len(row) != len(rows[0]) for row in rows):
        raise ValueError(f"{filename}: inconsistent table columns in {heading}")
    return [row for row in rows[2:] if not row[0].startswith("Total")]


def business_add(start: datetime, hours: float) -> datetime:
    current = start
    remaining = timedelta(hours=hours)
    while remaining > timedelta():
        if current.weekday() >= 5 or current.time().replace(tzinfo=None) >= time(18):
            current = (current + timedelta(days=1)).replace(hour=9, minute=0, second=0)
            continue
        if current.hour < 9:
            current = current.replace(hour=9, minute=0, second=0)
        available = current.replace(hour=18, minute=0, second=0) - current
        step = min(available, remaining)
        current += step
        remaining -= step
    return current


def utc(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat() if value else None


def ticket_row(ticket_id, service, priority, created, final_due, status, response_on_time,
               resolved=None, customer=None):
    response_hours = {"P1": 0.15, "P2": 0.25, "P3": 1, "P4": 6}[priority]
    if not response_on_time:
        response_hours = {"P2": 2, "P3": 5, "P4": 10}[priority]
    acknowledged = (
        created + timedelta(hours=response_hours)
        if priority == "P1" else business_add(created, response_hours)
    )
    mitigation_risk = (
        priority == "P1" and resolved is None
        and timedelta() <= created + timedelta(hours=4) - SNAPSHOT <= timedelta(hours=1)
    )
    return {
        "TicketID": ticket_id, "ServiceCode": service, "Priority": priority,
        "CustomerLabel": customer or "Fictional closed-ticket customer",
        "CreatedAtUTC": utc(created), "FirstResponseAtUTC": utc(acknowledged),
        "FinalDeadlineUTC": utc(final_due), "ResolvedAtUTC": utc(resolved),
        "SnapshotUTC": utc(SNAPSHOT), "IsResolved": resolved is not None,
        "FirstResponseOnTime": response_on_time,
        "ResolutionOnTime": resolved <= final_due if resolved else None,
        "ResolutionHours": (resolved - created).total_seconds() / 3600 if resolved else None,
        "FinalSLAStatus": status, "MitigationAtRisk": mitigation_risk,
    }


def build_dataset() -> dict[str, list[dict]]:
    owners = table_rows("architecture.md", "Support services and ownership")
    services = [
        dict(zip(("ServiceName", "ServiceCode", "OwningTeam", "Queue", "EscalationOwner"), row))
        for row in owners
    ]
    service_codes = {row["ServiceName"]: row["ServiceCode"] for row in services}
    service_metrics = table_rows("use-cases.md", "Service performance")
    statuses = [{
        "ServiceCode": service_codes[row[0]], "SnapshotUTC": utc(SNAPSHOT),
        "Availability": float(row[4].rstrip("%")) / 100,
        "AvailabilityTarget": float(row[5].rstrip("%")) / 100,
    } for row in service_metrics]
    tickets = []
    for index, row in enumerate(table_rows("use-cases.md", "Active-ticket ledger")):
        created = datetime.strptime(row[3], "%Y-%m-%d %H:%M").replace(tzinfo=IST)
        deadline = datetime.strptime(row[4], "%Y-%m-%d %H:%M").replace(tzinfo=IST)
        tickets.append(ticket_row(
            row[0], service_codes[row[1]], row[2], created, deadline, row[5], row[6] == "Yes",
            customer=f"Demo Customer {chr(65 + index)}",
        ))

    allocations = {
        "P1": {"PAY": 2, "IDN": 0, "ORD": 1, "NOT": 0},
        "P2": {"PAY": 6, "IDN": 5, "ORD": 4, "NOT": 2},
        "P3": {"PAY": 18, "IDN": 14, "ORD": 12, "NOT": 10},
        "P4": {"PAY": 12, "IDN": 8, "ORD": 8, "NOT": 6},
    }
    closed = []
    for priority, counts in allocations.items():
        priority_index = 0
        for service, count in counts.items():
            for _ in range(count):
                sequence = len(closed)
                created = datetime(2026, 10, 1 + sequence % 2, 9 + sequence % 5, tzinfo=IST)
                target = {"P1": 24, "P2": 8, "P3": 27, "P4": 45}[priority]
                breached = priority_index < {"P1": 0, "P2": 2, "P3": 3, "P4": 1}[priority]
                duration = target + 2 if breached else {
                    "P1": 2 + sequence % 4, "P2": 4 + sequence % 3,
                    "P3": 8 + sequence % 7, "P4": 18 + sequence % 9,
                }[priority]
                add_hours = (
                    (lambda value, hours: value + timedelta(hours=hours))
                    if priority == "P1" else business_add
                )
                deadline = add_hours(created, target)
                resolved = add_hours(created, duration)
                closed.append(ticket_row(
                    f"DEMO-SUP-{301 + sequence}", service, priority, created, deadline,
                    "Breached" if breached else "Met",
                    not (priority == "P3" and priority_index < 2), resolved,
                ))
                priority_index += 1
    tickets.extend(closed)
    scores = [5] * 58 + [4] * 28 + [3] * 10 + [2] * 4
    random.Random(20261014).shuffle(scores)
    surveys = [{
        "SurveyID": f"DEMO-SURVEY-{index + 1:03}",
        "TicketID": closed[index]["TicketID"], "Score": score,
    } for index, score in enumerate(scores)]
    dataset = {
        "support_services": services, "support_tickets": tickets,
        "support_surveys": surveys, "support_service_status": statuses,
    }
    validate_dataset(dataset)
    return dataset


def expected_metrics(dataset: dict[str, list[dict]]) -> dict:
    tickets = dataset["support_tickets"]
    resolved = [row for row in tickets if row["IsResolved"]]
    surveys = dataset["support_surveys"]
    return {
        "Opened": len(tickets), "Resolved": len(resolved), "Open": len(tickets) - len(resolved),
        "FirstResponse": sum(row["FirstResponseOnTime"] for row in tickets) / len(tickets),
        "Resolution": sum(row["ResolutionOnTime"] for row in resolved) / len(resolved),
        "AverageHours": sum(row["ResolutionHours"] for row in resolved) / len(resolved),
        "Overdue": sum(row["FinalSLAStatus"] == "Overdue" for row in tickets),
        "FinalRisk": sum(row["FinalSLAStatus"] == "At risk" for row in tickets),
        "MitigationRisk": sum(row["MitigationAtRisk"] for row in tickets),
        "CSAT": sum(row["Score"] for row in surveys) / len(surveys),
        "Surveys": len(surveys),
        "PositiveSurvey": sum(row["Score"] >= 4 for row in surveys) / len(surveys),
        "AvailabilityMisses": sum(
            row["Availability"] < row["AvailabilityTarget"]
            for row in dataset["support_service_status"]
        ),
    }


def expected_service_metrics(dataset: dict[str, list[dict]]) -> dict:
    result = {}
    for service in dataset["support_services"]:
        tickets = [row for row in dataset["support_tickets"] if row["ServiceCode"] == service["ServiceCode"]]
        resolved = [row for row in tickets if row["IsResolved"]]
        ids = {row["TicketID"] for row in tickets}
        surveys = [row for row in dataset["support_surveys"] if row["TicketID"] in ids]
        status = next(row for row in dataset["support_service_status"] if row["ServiceCode"] == service["ServiceCode"])
        result[service["ServiceName"]] = {
            "Open": len(tickets) - len(resolved), "Resolved": len(resolved),
            "CSAT": sum(row["Score"] for row in surveys) / len(surveys),
            "Resolution": sum(row["ResolutionOnTime"] for row in resolved) / len(resolved),
            "Availability": status["Availability"],
        }
    return result


def validate_dataset(dataset: dict[str, list[dict]]) -> None:
    for physical, (_, columns) in TABLES.items():
        names = {name for name, _ in columns}
        for row in dataset[physical]:
            if set(row) != names:
                raise ValueError(f"{physical}: unexpected columns")
            for name, kind in columns:
                value = row[name]
                nullable = physical == "support_tickets" and name in {
                    "ResolvedAtUTC", "ResolutionOnTime", "ResolutionHours",
                }
                if value is None and nullable:
                    continue
                valid = {
                    "string": isinstance(value, str),
                    "dateTime": isinstance(value, str),
                    "boolean": type(value) is bool,
                    "double": type(value) is float,
                    "int64": type(value) is int,
                }[kind]
                if not valid:
                    raise ValueError(f"{physical}: invalid {kind} in {name}")
                if kind == "dateTime" and datetime.fromisoformat(value).utcoffset() != timedelta():
                    raise ValueError(f"{physical}: {name} must be UTC")
    for physical, key in [
        ("support_services", "ServiceCode"), ("support_tickets", "TicketID"),
        ("support_surveys", "SurveyID"), ("support_service_status", "ServiceCode"),
    ]:
        keys = [row[key] for row in dataset[physical]]
        if len(keys) != len(set(keys)):
            raise ValueError(f"{physical}: duplicate {key}")
    tickets = dataset["support_tickets"]
    metrics = expected_metrics(dataset)
    expected = {
        "Opened": 120, "Resolved": 108, "Open": 12, "FirstResponse": 115 / 120,
        "Resolution": 102 / 108, "Overdue": 4, "FinalRisk": 2, "MitigationRisk": 1,
        "CSAT": 4.4, "Surveys": 100, "PositiveSurvey": 0.86, "AvailabilityMisses": 2,
    }
    for name, value in expected.items():
        if abs(metrics[name] - value) > 1e-9:
            raise ValueError(f"Support fixture mismatch for {name}: {metrics[name]} != {value}")
    ids = {row["TicketID"] for row in tickets}
    if len(ids) != len(tickets):
        raise ValueError("Duplicate ticket IDs")
    services = {row["ServiceCode"] for row in dataset["support_services"]}
    if any(row["ServiceCode"] not in services for row in tickets + dataset["support_service_status"]):
        raise ValueError("Row references an unknown service")
    if any(row["TicketID"] not in ids for row in dataset["support_surveys"]):
        raise ValueError("Survey references an unknown ticket")
    for priority in table_rows("use-cases.md", "Ticket performance by priority"):
        selected = [row for row in tickets if row["Priority"] == priority[0]]
        closed = [row for row in selected if row["IsResolved"]]
        actual = [
            len(selected), len(closed), len(selected) - len(closed),
            sum(row["FirstResponseOnTime"] for row in selected),
            sum(row["ResolutionOnTime"] for row in closed),
        ]
        if actual != [int(value) for value in priority[1:]]:
            raise ValueError(f"Priority totals disagree with private file: {priority[0]}")
    for service in table_rows("use-cases.md", "Service performance"):
        code = next(row["ServiceCode"] for row in dataset["support_services"] if row["ServiceName"] == service[0])
        selected = [row for row in tickets if row["ServiceCode"] == code]
        closed_count = sum(row["IsResolved"] for row in selected)
        if [len(selected), closed_count, len(selected) - closed_count] != [
            int(value) for value in service[1:4]
        ]:
            raise ValueError(f"Service totals disagree with private file: {service[0]}")
    for row in tickets:
        created = datetime.fromisoformat(row["CreatedAtUTC"])
        acknowledged = datetime.fromisoformat(row["FirstResponseAtUTC"])
        if not created <= acknowledged <= SNAPSHOT:
            raise ValueError(f"Invalid ticket chronology: {row['TicketID']}")
        priority = row["Priority"]
        target = {"P1": 24, "P2": 8, "P3": 27, "P4": 45}[priority]
        due = (created + timedelta(hours=target) if priority == "P1"
               else business_add(created.astimezone(IST), target))
        if datetime.fromisoformat(row["FinalDeadlineUTC"]) != due:
            raise ValueError(f"Incorrect SLA deadline: {row['TicketID']}")
        if row["IsResolved"]:
            resolved = datetime.fromisoformat(row["ResolvedAtUTC"])
            if not acknowledged <= resolved <= SNAPSHOT:
                raise ValueError(f"Invalid resolved-ticket chronology: {row['TicketID']}")
            if row["ResolutionOnTime"] != (resolved <= due):
                raise ValueError(f"Incorrect resolution flag: {row['TicketID']}")
        elif any(row[name] is not None for name in (
            "ResolvedAtUTC", "ResolutionOnTime", "ResolutionHours",
        )):
            raise ValueError(f"Unresolved ticket has resolution data: {row['TicketID']}")


def lineage(name: str, version: str = VERSION) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"foundry-iq-support/{version}/{name}"))


def model_definition(server: str, database: str, *, table_definitions=None,
                     measure_definitions=None, relationship_definitions=None,
                     version: str = VERSION, expression_name="SupportLakehouse",
                     display_folder="Support KPIs") -> dict:
    def m_quote(value):
        return '"' + value.replace('"', '""') + '"'

    tables = []
    for physical, (name, columns) in (table_definitions or TABLES).items():
        tables.append({
            "name": name, "lineageTag": lineage(name, version),
            "description": f"Fictional demo data, {version}.",
            "columns": [{
                "name": column, "dataType": data_type, "sourceColumn": column,
                "summarizeBy": "none", "lineageTag": lineage(f"{name}/{column}", version),
            } for column, data_type in columns],
            "partitions": [{
                "name": physical, "mode": "directLake",
                "source": {
                    "type": "entity", "entityName": physical,
                    "schemaName": "dbo", "expressionSource": expression_name,
                },
            }],
        })
    tables[1]["measures"] = [{
        "name": name, "expression": expression, "formatString": fmt,
        "description": description, "lineageTag": lineage(f"measure/{name}", version),
        "displayFolder": display_folder,
    } for name, expression, fmt, description in (measure_definitions or MEASURES)]
    relationships = relationship_definitions or [
        ("Tickets", "ServiceCode", "Services", "ServiceCode"),
        ("Surveys", "TicketID", "Tickets", "TicketID"),
        ("ServiceStatus", "ServiceCode", "Services", "ServiceCode"),
    ]
    return {
        "compatibilityLevel": 1702,
        "model": {
            "culture": "en-US", "sourceQueryCulture": "en-US",
            "defaultPowerBIDataSourceVersion": "powerBI_V3",
            "discourageImplicitMeasures": True,
            "annotations": [{"name": "SupportDemoDataset", "value": version}],
            "expressions": [{
                "name": expression_name, "kind": "m",
                "expression": (
                    f"let\n    Source = Sql.Database({m_quote(server)}, {m_quote(database)}, "
                    "[CreateNavigationProperties=false])\nin\n    Source"
                ),
            }],
            "tables": tables,
            "relationships": [{
                "name": lineage(f"relationship/{source}/{source_column}/{target}", version),
                "fromTable": source, "fromColumn": source_column,
                "toTable": target, "toColumn": target_column,
                "fromCardinality": "many", "toCardinality": "one",
                "crossFilteringBehavior": "oneDirection", "isActive": True,
            } for source, source_column, target, target_column in relationships],
        },
    }


def definition_part(path: str, value: dict) -> dict:
    return {
        "path": path, "payloadType": "InlineBase64",
        "payload": base64.b64encode(json.dumps(value, ensure_ascii=True).encode()).decode(),
    }


def semantic_payload(server: str, database: str) -> dict:
    return {
        "displayName": MODEL_NAME,
        "description": "Fictional support KPIs with Direct Lake tables and explicit DAX measures.",
        "definition": {"format": "TMSL", "parts": [
            definition_part("model.bim", model_definition(server, database)),
            definition_part("definition.pbism", PBISM),
        ]},
    }


def notebook_definition(dataset: dict[str, list[dict]], workspace: str, lakehouse: str) -> dict:
    schemas = {physical: columns for physical, (_, columns) in TABLES.items()}
    code = (
        "import json\nfrom datetime import datetime\n"
        "from pyspark.sql.types import StructType, StructField, StringType, "
        "TimestampType, BooleanType, DoubleType, LongType\n"
        "spark.conf.set('spark.sql.session.timeZone', 'UTC')\n"
        f"data = json.loads({json.dumps(dataset)!r})\n"
        f"schemas = json.loads({json.dumps(schemas)!r})\n"
        "types = {'string': StringType(), 'dateTime': TimestampType(), "
        "'boolean': BooleanType(), 'double': DoubleType(), 'int64': LongType()}\n"
        "for table, records in data.items():\n"
        "    columns = schemas[table]\n"
        "    schema = StructType([StructField(name, types[kind], True) for name, kind in columns])\n"
        "    rows = [tuple(datetime.fromisoformat(row[name]) if kind == 'dateTime' "
        "and row[name] is not None else row[name] for name, kind in columns) for row in records]\n"
        "    frame = spark.createDataFrame(rows, schema)\n"
        f"    path = 'abfss://{workspace}@onelake.dfs.fabric.microsoft.com/{lakehouse}/Tables/' + table\n"
        "    frame.write.format('delta').mode('overwrite').option('overwriteSchema', 'true').save(path)\n"
        "    count = spark.read.format('delta').load(path).count()\n"
        "    if count != len(records):\n"
        "        raise RuntimeError(f'{table}: persisted row count {count} != {len(records)}')\n"
        "    print(f'{table}: verified {count} rows')\n"
    )
    return {
        "nbformat": 4, "nbformat_minor": 5,
        "metadata": {
            "language_info": {"name": "python"},
            "kernel_info": {"name": "synapse_pyspark"},
        },
        "cells": [{
            "id": "support-fixture", "cell_type": "code", "metadata": {},
            "execution_count": None, "outputs": [], "source": code.splitlines(keepends=True),
        }],
    }


def data_agent_payload(workspace: str, semantic_model: str) -> dict:
    elements = []
    for _, (name, columns) in TABLES.items():
        children = [{
            "id": lineage(f"{name}/{column}"), "display_name": column,
            "type": "semantic_model.column", "data_type": kind, "is_selected": True,
        } for column, kind in columns]
        if name == "Tickets":
            children.extend({
                "id": lineage(f"measure/{measure}"), "display_name": measure,
                "type": "semantic_model.measure", "is_selected": True,
                "description": description,
            } for measure, _, _, description in MEASURES)
        elements.append({
            "id": lineage(name), "display_name": name,
            "type": "semantic_model.table", "is_selected": True, "children": children,
        })
    schema_root = "https://developer.microsoft.com/json-schemas/fabric/item/dataAgent/definition"
    instructions = (
        f"Use only the connected semantic model for {VERSION}, a fictional support dataset. "
        "The snapshot is 14 October 2026 17:00 IST (11:30 UTC), not today's live data. "
        "Use the named DAX measures rather than redefining KPI denominators. "
        "SLA deadlines and compliance flags already implement the internal business-hour rules. "
        "Timestamp columns are UTC; add 5 hours 30 minutes when reporting IST times. "
        "Average Resolution Hours is elapsed time from additional synthetic closed-ticket fixtures. "
        "Keep P1 mitigation risk separate from final-resolution risk. "
        "Do not invent revenue, real customer identities, completed actions or root causes. "
        "Do not send ticket content to external web tools. Return supporting model/table/measure names."
    )
    datasource = {
        "$schema": f"{schema_root}/dataSource/1.0.0/schema.json",
        "artifactId": semantic_model, "workspaceId": workspace,
        "displayName": MODEL_NAME, "type": "semantic_model",
        "userDescription": "Private fictional support tickets and governed KPI measures.",
        "dataSourceInstructions": instructions, "elements": elements,
    }
    fewshots = {
        "$schema": f"{schema_root}/fewShots/1.0.0/schema.json",
        "fewShots": [
            {"id": lineage("example/global"), "question": "Summarize support performance.", "query": VALIDATION_DAX},
            {"id": lineage("example/service"), "question": "Compare backlog and CSAT by service.",
             "query": "EVALUATE SUMMARIZECOLUMNS('Services'[ServiceName], \"Open\", [Open Tickets], \"CSAT\", [CSAT], \"SLA\", [Resolution Compliance %])"},
            {"id": lineage("example/overdue"), "question": "Which tickets are overdue at the snapshot?",
             "query": "EVALUATE SELECTCOLUMNS(FILTER('Tickets', 'Tickets'[IsResolved] = FALSE() && 'Tickets'[FinalSLAStatus] = \"Overdue\"), \"TicketID\", 'Tickets'[TicketID], \"Service\", 'Tickets'[ServiceCode], \"Priority\", 'Tickets'[Priority], \"DeadlineUTC\", 'Tickets'[FinalDeadlineUTC])"},
        ],
    }
    parts = [definition_part("Files/Config/data_agent.json", {
        "$schema": f"{schema_root}/dataAgent/2.1.0/schema.json",
    })]
    for stage in ("draft", "published"):
        prefix = f"Files/Config/{stage}/semantic_model-EnterpriseSupportSemanticModel"
        parts.extend([
            definition_part(f"{prefix}/datasource.json", datasource),
            definition_part(f"{prefix}/fewshots.json", fewshots),
            definition_part(f"Files/Config/{stage}/stage_config.json", {
                "$schema": f"{schema_root}/stageConfiguration/1.0.0/schema.json",
                "aiInstructions": instructions,
            }),
        ])
    parts.append(definition_part("Files/Config/publish_info.json", {
        "$schema": f"{schema_root}/publishInfo/1.0.0/schema.json",
        "description": f"Fictional support semantic-model POC, {VERSION}.",
    }))
    return {
        "displayName": "Enterprise Support Semantic Data Agent",
        "description": "Answers support questions using explicit measures in the support semantic model.",
        "definition": {"parts": parts},
    }


def write_artifacts(output: Path = OUTPUT_DIR) -> dict:
    dataset = build_dataset()
    output.mkdir(parents=True, exist_ok=True)
    for table, rows in dataset.items():
        with (output / f"{table}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=[name for name, _ in TABLES[table][1]])
            writer.writeheader()
            writer.writerows(rows)
    artifacts = {
        "dataset.json": dataset,
        "expected-metrics.json": expected_metrics(dataset),
        "expected-service-metrics.json": expected_service_metrics(dataset),
        "model.bim": model_definition("${SQL_ENDPOINT_SERVER}", "${SQL_DATABASE_NAME}"),
        "definition.pbism": PBISM,
        "semantic-model.payload.template.json": semantic_payload("${SQL_ENDPOINT_SERVER}", "${SQL_DATABASE_NAME}"),
        "data-agent.payload.template.json": data_agent_payload("${WORKSPACE_ID}", "${SEMANTIC_MODEL_ID}"),
        "CreateSupportSemanticTables.ipynb": notebook_definition(dataset, "${WORKSPACE_ID}", "${LAKEHOUSE_ID}"),
        "manifest.json": {
            "datasetVersion": VERSION, "snapshotIST": SNAPSHOT.isoformat(),
            "status": "prepared-locally-not-deployed",
            "tableRows": {name: len(rows) for name, rows in dataset.items()},
            "measureNames": [name for name, _, _, _ in MEASURES],
            "note": (
                "Synthetic data. The 12 active tickets and aggregate totals match the private files. "
                "Closed-ticket durations, individual survey assignments and derived service KPI breakdowns "
                "are additional fictional fixtures, not facts from those files. Connection and item "
                "placeholders are filled by the deployment script."
            ),
        },
    }
    for filename, value in artifacts.items():
        (output / filename).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    (output / "validate-measures.dax").write_text(VALIDATION_DAX + "\n", encoding="utf-8")
    (output / "validate-service-measures.dax").write_text(VALIDATION_SERVICE_DAX + "\n", encoding="utf-8")
    print(f"Prepared {len(dataset)} tables and {len(MEASURES)} measures in {output}")
    print("Local preparation only: no Azure or Fabric requests were made.")
    return dataset


def main() -> None:
    parser = argparse.ArgumentParser(description="Build fictional support data and semantic-model artifacts locally.")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()
    write_artifacts(args.output_dir)


if __name__ == "__main__":
    main()
