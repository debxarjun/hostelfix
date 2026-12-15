"""Business rules kept small and explicit for students to follow."""
from datetime import datetime, timedelta


def priority_for(category, severity):
    if severity == "Severe" or category == "Electricity":
        return "High"
    if severity == "Minor" and category in ("Furniture", "Cleaning"):
        return "Low"
    return "Medium"


def find_duplicates(db, complaint, exclude_id=None):
    """Find open complaints at the same reported place; never merge them."""
    sql = """SELECT c.*, u.name AS student_name FROM complaints c
             JOIN users u ON u.id=c.student_id
             WHERE c.category=? AND c.block_name=? AND c.location_type=?
             AND lower(c.location_detail)=lower(?) AND c.status NOT IN ('Resolved','Cancelled')"""
    params = [complaint["category"], complaint["block_name"], complaint["location_type"], complaint["location_detail"]]
    if exclude_id is not None:
        sql += " AND c.id<>?"
        params.append(exclude_id)
    sql += " ORDER BY c.created_at DESC"
    return db.execute(sql, params).fetchall()


def deadlines(db):
    values = {row["setting_key"]: int(row["setting_value"]) for row in db.execute("SELECT setting_key,setting_value FROM settings").fetchall()}
    return {"High": values.get("sla_high", 12), "Medium": values.get("sla_medium", 24), "Low": values.get("sla_low", 48)}


def refresh_overdue(db, now=None):
    """Stamp unresolved complaints once they pass their configured priority SLA."""
    now = now or datetime.now()
    limits = deadlines(db)
    rows = db.execute("SELECT id,student_id,priority,status,created_at FROM complaints WHERE status NOT IN ('Resolved','Cancelled') AND overdue_at IS NULL").fetchall()
    count = 0
    for row in rows:
        created = row["created_at"]
        if isinstance(created, str):
            created = datetime.fromisoformat(created)
        due_at = created + timedelta(hours=limits.get(row["priority"], 24))
        if now >= due_at:
            stamp = now.isoformat(sep=" ", timespec="seconds")
            db.execute("UPDATE complaints SET overdue_at=?,updated_at=? WHERE id=?", (stamp, stamp, row["id"]))
            admins = db.execute("SELECT id FROM users WHERE role='admin' AND is_active=1").fetchall()
            for admin in admins:
                db.execute("INSERT INTO notifications (user_id,complaint_id,message,created_at) VALUES (?,?,?,?)",
                           (admin["id"], row["id"], f"Complaint #{row['id']} has passed its {row['priority'].lower()} priority deadline.", stamp))
            count += 1
    if count:
        db.commit()
    return count


def record_status(db, complaint, actor_id, status, note):
    old_status = complaint["status"]
    now = datetime.now().isoformat(sep=" ", timespec="seconds")
    resolved_at = now if status == "Resolved" else complaint.get("resolved_at")
    db.execute("UPDATE complaints SET status=?,updated_at=?,resolved_at=? WHERE id=?", (status, now, resolved_at, complaint["id"]))
    db.execute("INSERT INTO complaint_history (complaint_id,changed_by,old_status,new_status,note,created_at) VALUES (?,?,?,?,?,?)",
               (complaint["id"], actor_id, old_status, status, note or f"Status changed to {status}", now))
    db.execute("INSERT INTO notifications (user_id,complaint_id,message,created_at) VALUES (?,?,?,?)",
               (complaint["student_id"], complaint["id"], f"Complaint #{complaint['id']} status changed to {status}.", now))
