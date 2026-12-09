
import requests
import sqlite3
import logging
from datetime import datetime, timezone

# API details
API_URL = "https://jsonplaceholder.typicode.com/users"

DB_NAME = "customers.db"

# Pagination settings
PAGE_SIZE = 5

# JSONPlaceholder does not support incremental sync
INCREMENTAL_SYNC = False


# Configure logging
logging.basicConfig(
    filename="sync_errors.log",
    level=logging.ERROR,
    format="%(asctime)s - %(levelname)s - %(message)s"
)


# Connect to database and create tables
def create_database():

    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            customer_id INTEGER PRIMARY KEY,
            name TEXT,
            email TEXT,
            phone TEXT,
            company TEXT,
            website TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sync_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER,
            status TEXT,
            sync_time TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sync_state (
            id INTEGER PRIMARY KEY,
            last_success TEXT
        )
    """)

    conn.commit()
    conn.close()


# Get the previous successful synchronization time
def get_last_sync():

    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT last_success
        FROM sync_state
        WHERE id = 1
    """)

    result = cursor.fetchone()
    conn.close()

    return result[0] if result else None


# Fetch customer records from API
def fetch_customers():

    customers = []
    page = 1

    last_sync = get_last_sync()

    while True:

        params = {
            "_page": page,
            "_limit": PAGE_SIZE
        }

        # Use incremental sync if supported by the API
        if INCREMENTAL_SYNC and last_sync:
            params["modified_since"] = last_sync

        print(f"Fetching page {page}...")

        response = requests.get(
            API_URL,
            params=params,
            timeout=15
        )

        response.raise_for_status()

        data = response.json()

        if not data:
            break

        customers.extend(data)

        page += 1

    return customers


# Synchronize records with local database
def synchronize_customers(customers):

    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    inserted = 0
    updated = 0
    unchanged = 0

    sync_time = datetime.now(timezone.utc).isoformat()

    try:

        for customer in customers:

            customer_id = customer["id"]

            name = customer.get("name", "")
            email = customer.get("email", "")
            phone = customer.get("phone", "")
            company = customer.get("company", {}).get("name", "")
            website = customer.get("website", "")

            cursor.execute("""
                SELECT name, email, phone, company, website
                FROM customers
                WHERE customer_id = ?
            """, (customer_id,))

            existing = cursor.fetchone()

            new_data = (
                name, email, phone, company, website
            )

            if existing is None:

                # Insert new customer
                cursor.execute("""
                    INSERT INTO customers
                    (customer_id, name, email, phone, company, website)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (customer_id, *new_data))

                status = "Inserted"
                inserted += 1

            elif existing != new_data:

                # Update existing customer
                cursor.execute("""
                    UPDATE customers
                    SET name = ?,
                        email = ?,
                        phone = ?,
                        company = ?,
                        website = ?
                    WHERE customer_id = ?
                """, (*new_data, customer_id))

                status = "Updated"
                updated += 1

            else:

                # No changes detected
                status = "Unchanged"
                unchanged += 1

            # Maintain synchronization log
            cursor.execute("""
                INSERT INTO sync_log
                (customer_id, status, sync_time)
                VALUES (?, ?, ?)
            """, (customer_id, status, sync_time))

            print(f"Customer {customer_id}: {status}")

        # Save the latest successful sync time
        cursor.execute("""
            INSERT INTO sync_state (id, last_success)
            VALUES (1, ?)
            ON CONFLICT(id)
            DO UPDATE SET last_success = excluded.last_success
        """, (sync_time,))

        conn.commit()

    except sqlite3.Error:
        conn.rollback()
        raise

    finally:
        conn.close()

    return inserted, updated, unchanged


# Main program
def main():

    create_database()

    try:

        print("Starting customer synchronization...\n")

        customers = fetch_customers()

        print(f"\nTotal customers fetched: {len(customers)}\n")

        inserted, updated, unchanged = synchronize_customers(
            customers
        )

        print("\nSynchronization completed successfully!")

        print("Inserted:", inserted)
        print("Updated:", updated)
        print("Unchanged:", unchanged)

    except requests.RequestException as error:

        logging.exception("API synchronization failed")
        print("API Error:", error)

    except sqlite3.Error as error:

        logging.exception("Database synchronization failed")
        print("Database Error:", error)

    except (KeyError, TypeError, ValueError) as error:

        logging.exception("Invalid customer API response")
        print("Data Error:", error)


if __name__ == "__main__":
    main()
