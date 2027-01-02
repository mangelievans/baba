import os
import tempfile
import unittest
from unittest.mock import patch

import app as app_module


class AccountSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_testing = app_module.app.config["TESTING"]
        self.db_patch = patch.object(
            app_module, "DB_PATH", os.path.join(self.temp_dir.name, "test.db")
        )
        self.db_patch.start()
        app_module.create_table()

        conn = app_module.get_db()
        user = conn.execute(
            "INSERT INTO users (name, username, password) VALUES (?, ?, ?)",
            ("First User", "first_user", "hash"),
        )
        other_user = conn.execute(
            "INSERT INTO users (name, username, password) VALUES (?, ?, ?)",
            ("Second User", "second_user", "hash"),
        )
        self.user_id = user.lastrowid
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

    def test_mobile_account_menu_includes_profile_settings_and_logout(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'id="mobile-menu-toggle"', response.data)
        self.assertIn(b'href="/user/first_user"', response.data)
        self.assertIn(b'href="/settings"', response.data)
        self.assertIn(b'>Log out</span>', response.data)

    def test_account_settings_update_name_username_and_session(self):
        response = self.client.post("/settings", data={
            "name": "Updated Name",
            "username": "updated_name",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/user/updated_name")

        conn = app_module.get_db()
        user = conn.execute(
            "SELECT name, username FROM users WHERE id = ?",
            (self.user_id,),
        ).fetchone()
        conn.close()
        self.assertEqual((user["name"], user["username"]),
                         ("Updated Name", "updated_name"))
        with self.client.session_transaction() as browser_session:
            self.assertEqual(browser_session["username"], "updated_name")

    def test_duplicate_username_is_rejected_case_insensitively(self):
        response = self.client.post("/settings", data={
            "name": "First User",
            "username": "SECOND_USER",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/settings")

        conn = app_module.get_db()
        username = conn.execute(
            "SELECT username FROM users WHERE id = ?",
            (self.user_id,),
        ).fetchone()["username"]
        conn.close()
        self.assertEqual(username, "first_user")

    def test_invalid_username_is_rejected(self):
        response = self.client.post("/settings", data={
            "name": "First User",
            "username": "bad username",
        })
        self.assertEqual(response.headers["Location"], "/settings")
        conn = app_module.get_db()
        username = conn.execute(
            "SELECT username FROM users WHERE id = ?",
            (self.user_id,),
        ).fetchone()["username"]
        conn.close()
        self.assertEqual(username, "first_user")

    def test_settings_require_authentication(self):
        with self.client.session_transaction() as browser_session:
            browser_session.clear()
        response = self.client.get("/settings")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/login")


if __name__ == "__main__":
    unittest.main()
