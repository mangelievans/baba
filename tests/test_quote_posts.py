import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import app as app_module


class QuotePostTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_testing = app_module.app.config["TESTING"]
        self.db_patch = patch.object(
            app_module, "DB_PATH", os.path.join(self.temp_dir.name, "test.db")
        )
        self.db_patch.start()
        app_module.create_table()

        conn = app_module.get_db()
        author = conn.execute(
            "INSERT INTO users (name, username, password) VALUES (?, ?, ?)",
            ("Original Author", "original_author", "hash"),
        )
        quoter = conn.execute(
            "INSERT INTO users (name, username, password) VALUES (?, ?, ?)",
            ("Quoter", "quoter", "hash"),
        )
        original = conn.execute("""
        INSERT INTO posts (user_id, content) VALUES (?, ?)""",
        (author.lastrowid, "Original post text"))
        self.author_id = author.lastrowid
        self.quoter_id = quoter.lastrowid
        self.original_post_id = original.lastrowid
        conn.commit()
        conn.close()

        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = self.quoter_id
            browser_session["username"] = "quoter"

    def tearDown(self):
        app_module.app.config["TESTING"] = self.previous_testing
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_quote_page_shows_source_and_creates_quote_post(self):
        quote_page = self.client.get(
            f"/post/{self.original_post_id}/quote"
        )
        self.assertEqual(quote_page.status_code, 200)
        self.assertIn(b"Original post text", quote_page.data)
        self.assertIn(b"Post quote", quote_page.data)

        response = self.client.post(
            f"/post/{self.original_post_id}/quote",
            data={"content": "Adding my perspective"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.headers["Location"],
            f"/user/original_author#post-{self.original_post_id}",
        )

        conn = app_module.get_db()
        quote = conn.execute("""
        SELECT user_id, content, quoted_post_id
        FROM posts WHERE user_id = ? AND quoted_post_id = ?""",
        (self.quoter_id, self.original_post_id)).fetchone()
        notification = conn.execute("""
        SELECT actor_id, kind, post_id
        FROM notifications WHERE recipient_id = ?""",
        (self.author_id,)).fetchone()
        conn.close()

        self.assertEqual(quote["user_id"], self.quoter_id)
        self.assertEqual(quote["content"], "Adding my perspective")
        self.assertEqual(quote["quoted_post_id"], self.original_post_id)
        self.assertEqual(notification["actor_id"], self.quoter_id)
        self.assertEqual(notification["kind"], "quote")
        self.assertEqual(notification["post_id"], self.original_post_id)

        feed = self.client.get("/")
        self.assertIn(b'class="quoted-post-card"', feed.data)
        self.assertIn(b"Original post text", feed.data)
        self.assertIn(b"Adding my perspective", feed.data)

        profile = self.client.get("/user/quoter")
        self.assertIn(b'class="quoted-post-card"', profile.data)
        self.assertIn(b"Original post text", profile.data)

        search = self.client.get("/search?q=perspective")
        self.assertIn(b'class="quoted-post-card"', search.data)
        self.assertIn(b"Original post text", search.data)

    def test_quote_can_be_created_without_commentary(self):
        response = self.client.post(
            f"/post/{self.original_post_id}/quote",
            data={"content": ""},
        )
        self.assertEqual(response.status_code, 302)

        conn = app_module.get_db()
        quote = conn.execute("""
        SELECT content, quoted_post_id FROM posts
        WHERE user_id = ? AND quoted_post_id = ?""",
        (self.quoter_id, self.original_post_id)).fetchone()
        conn.close()
        self.assertEqual(quote["content"], "")
        self.assertEqual(quote["quoted_post_id"], self.original_post_id)

    def test_quote_returns_to_same_page_and_rejects_external_return_urls(self):
        quote_page = self.client.get(
            f"/post/{self.original_post_id}/quote",
            headers={"Referer": "http://localhost/user/quoter"},
        )
        self.assertIn(b'name="return_to" value="/user/quoter"', quote_page.data)

        response = self.client.post(
            f"/post/{self.original_post_id}/quote",
            data={
                "content": "Safe quote",
                "return_to": "https://example.com/",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.headers["Location"],
            f"/user/original_author#post-{self.original_post_id}",
        )

    def test_reply_json_response_contains_reply_and_updated_count(self):
        response = self.client.post(
            f"/post/{self.original_post_id}/reply",
            data={"content": "A quick reply"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(response.status_code, 201)
        payload = response.get_json()
        self.assertEqual(payload["reply"]["content"], "A quick reply")
        self.assertEqual(payload["reply"]["username"], "quoter")
        self.assertEqual(payload["reply_count"], 1)

    def test_reply_json_errors_are_explicit(self):
        empty_reply = self.client.post(
            f"/post/{self.original_post_id}/reply",
            data={"content": "  "},
            headers={"Accept": "application/json"},
        )
        missing_post = self.client.post(
            "/post/99999/reply",
            data={"content": "Reply"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(empty_reply.status_code, 400)
        self.assertEqual(empty_reply.get_json()["error"], "Reply cannot be empty.")
        self.assertEqual(missing_post.status_code, 404)

    def test_nonexistent_post_cannot_be_quoted(self):
        response = self.client.get("/post/99999/quote")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")

        conn = app_module.get_db()
        count = conn.execute(
            "SELECT COUNT(*) FROM posts WHERE user_id = ?",
            (self.quoter_id,),
        ).fetchone()[0]
        conn.close()
        self.assertEqual(count, 0)

    def test_quoting_requires_authentication(self):
        with self.client.session_transaction() as browser_session:
            browser_session.clear()
        response = self.client.get(
            f"/post/{self.original_post_id}/quote"
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/login")

    def test_existing_database_is_migrated_and_quote_survives_source_deletion(self):
        migration_path = os.path.join(self.temp_dir.name, "legacy.db")
        conn = sqlite3.connect(migration_path)
        conn.execute("""
        CREATE TABLE posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.close()

        with patch.object(app_module, "DB_PATH", migration_path):
            app_module.create_table()
            conn = app_module.get_db()
            columns = {
                row["name"] for row in conn.execute("PRAGMA table_info(posts)")
            }
            self.assertIn("quoted_post_id", columns)

            author = conn.execute(
                "INSERT INTO users (name, username, password) VALUES (?, ?, ?)",
                ("Source", "source", "hash"),
            )
            quoter = conn.execute(
                "INSERT INTO users (name, username, password) VALUES (?, ?, ?)",
                ("Quoter", "quote_maker", "hash"),
            )
            original = conn.execute("""
            INSERT INTO posts (user_id, content) VALUES (?, ?)""",
            (author.lastrowid, "Original"))
            quote = conn.execute("""
            INSERT INTO posts (user_id, content, quoted_post_id)
            VALUES (?, ?, ?)""",
            (quoter.lastrowid, "My quote", original.lastrowid))
            conn.execute("DELETE FROM posts WHERE id = ?", (original.lastrowid,))
            quoted_id = conn.execute(
                "SELECT quoted_post_id FROM posts WHERE id = ?",
                (quote.lastrowid,),
            ).fetchone()["quoted_post_id"]
            conn.commit()
            conn.close()
        self.assertIsNone(quoted_id)


if __name__ == "__main__":
    unittest.main()
