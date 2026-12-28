"""Deterministic priority and recurrence rules, with reasons stored for review."""
from datetime import datetime, timedelta
import json


RULE_VERSION = "hostelfix-rules-1"
LEVELS = ("LOW", "MEDIUM", "HIGH", "CRITICAL")


def assess_complaint(db, complaint, now=None):
    now = now or datetime.now()
    since = (now - timedelta(days=30)).isoformat(sep=" ", timespec="seconds")
    recent = db.execute("""SELECT COUNT(*) AS reports,COUNT(DISTINCT student_id) AS students
        FROM complaints WHERE category=? AND block_name=? AND location_type=?
        AND lower(location_detail)=lower(?) AND created_at>=?""",
        (complaint["category"], complaint["block_name"], complaint["location_type"],
         complaint["location_detail"], since)).fetchone()
    reports = int(recent["reports"] or 0)
    recurrence_count = max(0, reports - 1)
    affected = max(1, int(recent["students"] or 0))
    reasons = []
    if complaint["category"] == "Electricity":
        level = "CRITICAL"
        reasons.append("Electrical complaints are escalated as critical for immediate warden review.")
    else:
        level = {"Minor": "LOW", "Moderate": "MEDIUM", "Severe": "HIGH"}.get(complaint["severity"], "MEDIUM")
        reasons.append(f"Student-reported severity is {complaint['severity'].lower()}.")
    if recurrence_count:
        reasons.append(f"{recurrence_count} other same-category reports were recorded at this location in the last 30 days.")
    if affected > 1:
        reasons.append(f"{affected} distinct students reported this location in the last 30 days.")
    if (recurrence_count >= 3 or affected >= 5) and level != "CRITICAL":
        level = LEVELS[min(LEVELS.index(level) + 1, len(LEVELS) - 1)]
        reasons.append("Repeated reports or reports from multiple students raised urgency by one level.")
    elif not recurrence_count and affected == 1:
        reasons.append("No matching repeat report was found in the last 30 days.")
    legacy = "High" if level in {"HIGH", "CRITICAL"} else "Medium" if level == "MEDIUM" else "Low"
    return {"urgency_level": level, "legacy_priority": legacy,
            "recurrence_count": recurrence_count, "affected_students": affected,
            "reasons": reasons, "rule_version": RULE_VERSION}


def store_assessment(db, complaint, assessment, created_at):
    db.execute("""INSERT INTO maintenance_assessments
        (complaint_id,urgency_level,legacy_priority,recurrence_count,affected_students,reasons_json,rule_version,created_at)
        VALUES (?,?,?,?,?,?,?,?)""",
        (complaint["id"], assessment["urgency_level"], assessment["legacy_priority"],
         assessment["recurrence_count"], assessment["affected_students"],
         json.dumps(assessment["reasons"], ensure_ascii=False), assessment["rule_version"], created_at))

