"""One-shot SLA escalation command for a hosting provider's scheduled job."""
import db as database
from app import app
from services import refresh_overdue


def main():
    connection = database.connect(app.config)
    try:
        count = refresh_overdue(connection)
        print(f"Updated {count} overdue complaint(s).")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
