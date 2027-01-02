import os
import tempfile
import unittest
from unittest.mock import patch

import app as app_module


class UpdatePollingTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_testing = app_module.app.config["TESTING"]
        self.db_patch = patch.object(
            app_module, "DB_PATH", os.path.join(self.temp_dir.name, "test.db")
        )
        self.db_patch.start()
        app_module.create_table()

        conn = app_module.get_db()
        first_user = conn.execute(
            "INSERT INTO users (name, username, password) VALUES (?, ?, ?)",
            ("First User", "first_user", "hash"),
        )
        second_user = conn.execute(
            "INSERT INTO users (name, username, password) VALUES (?, ?, ?)",
            ("Second User", "second_user", "hash"),
        )
        self.user_id = first_user.lastrowid
        self.other_user_id = second_user.lastrowid
        conn.commit()
        conn.close()

        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = self.user_id
            browser_session["username"] = "first_user"

    def tearDown(self):
        app_module.app.config["TESTING"] = self.previous_testing
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_message_updates_are_incremental_json(self):
        conn = app_module.get_db()
        message = conn.execute("""
        INSERT INTO messages (sender_id, recipient_id, content)
        VALUES (?, ?, ?)""",
        (self.other_user_id, self.user_id, "Hello"))
        conn.commit()
        conn.close()

        response = self.client.get(
            "/messages/second_user/events?after=0",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response.get_json()["messages"]],
            [message.lastrowid],
        )
        self.assertEqual(response.get_json()["unread_message_count"], 0)
        conn = app_module.get_db()
        self.assertIsNotNone(
            conn.execute(
                "SELECT read_at FROM messages WHERE id = ?",
                (message.lastrowid,),
            ).fetchone()["read_at"]
        )
        conn.close()

        next_response = self.client.get(
            f"/messages/second_user/events?after={message.lastrowid}",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(next_response.get_json()["messages"], [])

    def test_unread_message_badge_counts_received_messages_until_thread_opened(self):
        conn = app_module.get_db()
        conn.execute("""
        INSERT INTO messages (sender_id, recipient_id, content)
        VALUES (?, ?, ?)""",
        (self.other_user_id, self.user_id, "First incoming message"))
        conn.execute("""
        INSERT INTO messages (sender_id, recipient_id, content)
        VALUES (?, ?, ?)""",
        (self.other_user_id, self.user_id, "Second incoming message"))
        conn.execute("""
        INSERT INTO messages (sender_id, recipient_id, content)
        VALUES (?, ?, ?)""",
        (self.user_id, self.other_user_id, "Outgoing message"))
        conn.commit()
        conn.close()

        home_response = self.client.get("/")
        self.assertEqual(home_response.status_code, 200)
        home_html = home_response.get_data(as_text=True)
        self.assertRegex(home_html, r'id="message-badge"[^>]*>2</span>')
        self.assertIn('aria-label="Messages, 2 unread"', home_html)

        thread_response = self.client.get("/messages/second_user")
        self.assertEqual(thread_response.status_code, 200)
        thread_html = thread_response.get_data(as_text=True)
        self.assertRegex(
            thread_html,
            r'id="message-badge"[^>]*hidden[^>]*>0</span>',
        )
        conn = app_module.get_db()
        unread_count = conn.execute("""
        SELECT COUNT(*) FROM messages
        WHERE recipient_id = ? AND read_at IS NULL""",
        (self.user_id,)).fetchone()[0]
        conn.close()
        self.assertEqual(unread_count, 0)

    def test_existing_message_rows_are_migrated_as_read(self):
        conn = app_module.get_db()
        conn.execute("DROP TABLE notifications")
        conn.execute("DROP TABLE messages")
        conn.execute("""
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL,
            recipient_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("""
        INSERT INTO messages (sender_id, recipient_id, content, created_at)
        VALUES (?, ?, ?, ?)""",
        (self.other_user_id, self.user_id, "Legacy message", "2025-02-03 04:05:06"))
        conn.commit()
        conn.close()

        app_module.create_table()

        conn = app_module.get_db()
        message = conn.execute(
            "SELECT read_at FROM messages WHERE content = ?",
            ("Legacy message",),
        ).fetchone()
        self.assertEqual(message["read_at"], "2025-02-03 04:05:06")
        conn.close()

    def test_old_eventsource_clients_are_closed_without_streaming(self):
        message_response = self.client.get(
            "/messages/second_user/events",
            headers={"Accept": "text/event-stream"},
        )
        notification_response = self.client.get(
            "/notifications/events",
            headers={"Accept": "text/event-stream"},
        )
        self.assertEqual(message_response.status_code, 204)
        self.assertEqual(notification_response.status_code, 204)

    def test_notification_updates_return_new_rows_and_unread_count(self):
        conn = app_module.get_db()
        app_module.create_notification(
            conn, self.user_id, self.other_user_id, "like"
        )
        conn.commit()
        conn.close()

        response = self.client.get(
            "/notifications/events?after=0",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(len(payload["notifications"]), 1)
        self.assertEqual(payload["notifications"][0]["actor_username"], "second_user")
        self.assertEqual(payload["unread_count"], 1)
        self.assertEqual(payload["unread_message_count"], 0)

    def test_database_connections_use_wal_busy_timeout_and_lookup_indexes(self):
        conn = app_module.get_db()
        self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertEqual(conn.execute("PRAGMA busy_timeout").fetchone()[0], 5000)

        indexes = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            )
        }
        self.assertTrue({
            "likes_post_id",
            "reposts_post_id",
            "replies_post_created_id",
            "notifications_recipient_id",
        }.issubset(indexes))

        query_plans = {
            "likes_post_id": """
                EXPLAIN QUERY PLAN
                SELECT COUNT(*) FROM likes WHERE post_id = ?""",
            "reposts_post_id": """
                EXPLAIN QUERY PLAN
                SELECT COUNT(*) FROM reposts WHERE post_id = ?""",
            "replies_post_created_id": """
                EXPLAIN QUERY PLAN
                SELECT id FROM replies
                WHERE post_id = ? ORDER BY created_at, id""",
            "notifications_recipient_id": """
                EXPLAIN QUERY PLAN
                SELECT id FROM notifications
                WHERE recipient_id = ? ORDER BY id""",
        }
        for index_name, query in query_plans.items():
            details = [
                row["detail"] for row in conn.execute(query, (self.user_id,))
            ]
            self.assertTrue(
                any(index_name in detail for detail in details),
                f"Query plan does not use {index_name}: {details}",
            )
        conn.close()


if __name__ == "__main__":
    unittest.main()
