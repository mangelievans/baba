import argparse
import ctypes
import errno
import os
import random
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from ctypes import wintypes

from werkzeug.security import generate_password_hash


DATABASE_PATH = Path(
    os.environ.get("BABAFY_BOT_DATABASE", os.environ.get("DB_PATH", "baba.db"))
).resolve()
AGENT_COUNT = 100
POST_INTERVAL_SECONDS = 60
CAMPAIGN_DURATION_SECONDS = 24 * 60 * 60
MAX_POSTS = CAMPAIGN_DURATION_SECONDS // POST_INTERVAL_SECONDS
AGENT_BIO = "Automated BabaFy demo account."

FIRST_NAMES = (
    "Ari", "Casey", "Devin", "Emery", "Finley", "Hayden", "Jamie", "Jules",
    "Kai", "Lane", "Logan", "Morgan", "Noel", "Parker", "Quinn", "Reese",
    "Remy", "Riley", "Rowan", "Sage", "Sam", "Skyler", "Taylor", "Toby",
)
LAST_NAMES = (
    "Avery", "Bennett", "Brooks", "Carter", "Ellis", "Fox", "Gray", "Harper",
    "Jordan", "Kelly", "Kim", "Lee", "Miller", "Morgan", "Perry", "Reed",
    "Rivera", "Shaw", "Stone", "Taylor", "Turner", "Wells", "Young", "Zhou",
)
POST_TOPICS = (
    "found a cozy place to study",
    "put together a new playlist",
    "tried a new coffee spot",
    "took a break for a short walk",
    "finally organized my notes",
    "watched the sunset on the way home",
    "found a recipe worth trying",
    "started a book I have been meaning to read",
    "had a great conversation with a friend",
    "made time for a little creative project",
    "discovered a new podcast",
    "enjoyed a quiet morning",
)
POST_QUESTIONS = (
    "What has been the highlight of your day?",
    "Any recommendations for next time?",
    "What are you listening to lately?",
    "Hope everyone is having a good week.",
    "What small thing made you smile today?",
    "Share your favorite local spot below.",
    "What should I try next?",
    "Taking it one step at a time.",
)


def connect_db():
    if not DATABASE_PATH.is_file():
        raise FileNotFoundError(
            "BabaFy database not found at {}. Start the web app once before "
            "running the bot campaign.".format(DATABASE_PATH)
        )
    conn = sqlite3.connect(str(DATABASE_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def ensure_campaign_table(conn):
    conn.execute("""
    CREATE TABLE IF NOT EXISTS babafy_bot_campaign (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        pid INTEGER NOT NULL,
        status TEXT NOT NULL,
        started_at TEXT NOT NULL,
        ends_at TEXT NOT NULL,
        posts_published INTEGER NOT NULL DEFAULT 0
    )""")


def process_is_running(pid):
    if os.name == "nt":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        open_process = kernel32.OpenProcess
        open_process.argtypes = (
            wintypes.DWORD, wintypes.BOOL, wintypes.DWORD
        )
        open_process.restype = wintypes.HANDLE
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = (wintypes.HANDLE,)
        close_handle.restype = wintypes.BOOL
        handle = open_process(0x1000, False, pid)
        if handle:
            close_handle(handle)
            return True
        error_code = ctypes.get_last_error()
        if error_code == 5:
            return True
        if error_code in {87, 1168}:
            return False
        raise OSError(error_code, "Could not determine whether process is running.")

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError as error:
        if error.errno == errno.ESRCH:
            return False
        if error.errno == errno.EPERM:
            return True
        raise
    return True


def ensure_agent_pool(conn):
    agents = conn.execute("""
    SELECT id, username FROM users
    WHERE username LIKE 'babafy_bot_%' AND bio = ?
    ORDER BY id LIMIT ?""",
    (AGENT_BIO, AGENT_COUNT)).fetchall()
    agents = [(row["id"], row["username"]) for row in agents]
    if len(agents) >= AGENT_COUNT:
        return agents

    password_hash = generate_password_hash(secrets.token_urlsafe(32))
    while len(agents) < AGENT_COUNT:
        first_name = random.choice(FIRST_NAMES)
        last_name = random.choice(LAST_NAMES)
        username = "babafy_bot_{}".format(secrets.token_hex(5))
        try:
            cursor = conn.execute("""
            INSERT INTO users (name, username, password, profile_photo_path, bio)
            VALUES (?, ?, ?, ?, ?)""",
            (
                "{} {}".format(first_name, last_name),
                username,
                password_hash,
                "uploads/avatars/image.png",
                AGENT_BIO
            ))
        except sqlite3.IntegrityError:
            continue
        agents.append((cursor.lastrowid, username))
    return agents


def begin_campaign(conn):
    conn.execute("BEGIN IMMEDIATE")
    tables = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    if not {"users", "posts"}.issubset(tables):
        conn.rollback()
        raise RuntimeError(
            "The users/posts tables are missing. Start the web app once first."
        )

    existing = conn.execute(
        "SELECT pid, status FROM babafy_bot_campaign WHERE id = 1"
    ).fetchone()
    if (existing is not None
            and existing["status"] in {"running", "stop_requested"}
            and process_is_running(existing["pid"])):
        conn.rollback()
        raise RuntimeError(
            "A BabaFy bot campaign is already active (PID {}).".format(
                existing["pid"]
            )
        )

    agents = ensure_agent_pool(conn)
    started_at = datetime.now(timezone.utc)
    ends_at = started_at + timedelta(seconds=CAMPAIGN_DURATION_SECONDS)
    conn.execute("""
    INSERT OR REPLACE INTO babafy_bot_campaign
        (id, pid, status, started_at, ends_at, posts_published)
    VALUES (1, ?, 'running', ?, ?, 0)""",
    (os.getpid(), started_at.isoformat(), ends_at.isoformat()))
    conn.commit()
    return agents, started_at, ends_at


def create_post_text():
    return "Automated demo post: {}. {}".format(
        random.choice(POST_TOPICS),
        random.choice(POST_QUESTIONS)
    )


def campaign_status(conn, pid):
    row = conn.execute(
        "SELECT status FROM babafy_bot_campaign WHERE id = 1 AND pid = ?",
        (pid,)
    ).fetchone()
    return row["status"] if row is not None else "stopped"


def publish_post(conn, pid, agent, content, post_number):
    conn.execute("BEGIN IMMEDIATE")
    row = conn.execute(
        "SELECT status FROM babafy_bot_campaign WHERE id = 1 AND pid = ?",
        (pid,)
    ).fetchone()
    if row is None or row["status"] != "running":
        conn.rollback()
        return False

    conn.execute(
        "INSERT INTO posts (user_id, content) VALUES (?, ?)",
        (agent[0], content)
    )
    conn.execute("""
    UPDATE babafy_bot_campaign SET posts_published = ?
    WHERE id = 1 AND pid = ?""",
    (post_number, pid))
    conn.commit()
    return True


def finish_campaign(conn, pid, status):
    conn.execute("""
    UPDATE babafy_bot_campaign SET status = ?
    WHERE id = 1 AND pid = ? AND status IN ('running', 'stop_requested')""",
    (status, pid))
    conn.commit()


def show_status(conn):
    row = conn.execute(
        "SELECT pid, status, started_at, ends_at, posts_published "
        "FROM babafy_bot_campaign WHERE id = 1"
    ).fetchone()
    if row is None:
        print("No BabaFy bot campaign has run.")
        return
    print(
        "Status: {status}; PID: {pid}; posts: {posts_published}; "
        "started: {started_at}; ends: {ends_at}".format(**dict(row))
    )


def request_stop(conn):
    cursor = conn.execute("""
    UPDATE babafy_bot_campaign SET status = 'stop_requested'
    WHERE id = 1 AND status = 'running'""")
    conn.commit()
    if cursor.rowcount:
        print("Stop requested; the worker will finish within a few seconds.")
    else:
        print("No active BabaFy bot campaign.")


def run_campaign(conn):
    ensure_campaign_table(conn)
    agents, started_at, ends_at = begin_campaign(conn)
    pid = os.getpid()
    deadline = time.monotonic() + CAMPAIGN_DURATION_SECONDS
    next_post_at = time.monotonic()
    post_number = 0
    print(
        "Started BabaFy bot campaign with {} accounts, one post per minute "
        "for 24 hours (maximum {} posts).".format(len(agents), MAX_POSTS),
        flush=True
    )
    print("Started at {} UTC; ends at {} UTC.".format(
        started_at.isoformat(), ends_at.isoformat()), flush=True)

    try:
        while post_number < MAX_POSTS and time.monotonic() < deadline:
            if campaign_status(conn, pid) != "running":
                finish_campaign(conn, pid, "stopped")
                print("BabaFy bot campaign stopped.", flush=True)
                return

            agent = agents[post_number % len(agents)]
            content = create_post_text()
            next_number = post_number + 1
            if not publish_post(conn, pid, agent, content, next_number):
                finish_campaign(conn, pid, "stopped")
                print("BabaFy bot campaign stopped.", flush=True)
                return

            post_number = next_number
            print(
                "Published post {}/{} as @{}.".format(
                    post_number, MAX_POSTS, agent[1]
                ),
                flush=True
            )
            next_post_at += POST_INTERVAL_SECONDS
            while time.monotonic() < next_post_at and time.monotonic() < deadline:
                if campaign_status(conn, pid) != "running":
                    finish_campaign(conn, pid, "stopped")
                    print("BabaFy bot campaign stopped.", flush=True)
                    return
                time.sleep(min(5, next_post_at - time.monotonic()))

        finish_campaign(conn, pid, "completed")
        print(
            "BabaFy bot campaign completed after {} posts.".format(post_number),
            flush=True
        )
    except KeyboardInterrupt:
        finish_campaign(conn, pid, "stopped")
        print("BabaFy bot campaign stopped.", flush=True)
    except Exception:
        finish_campaign(conn, pid, "failed")
        raise


def main():
    parser = argparse.ArgumentParser(
        description="Manage the 100-account BabaFy demo posting campaign."
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--status", action="store_true")
    actions.add_argument("--stop", action="store_true")
    args = parser.parse_args()

    conn = connect_db()
    try:
        ensure_campaign_table(conn)
        conn.commit()
        if args.status:
            show_status(conn)
        elif args.stop:
            request_stop(conn)
        else:
            run_campaign(conn)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
