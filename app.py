from flask import Flask, Response, abort, jsonify, render_template, send_from_directory, url_for, request, redirect, flash, session
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.exceptions import RequestEntityTooLarge
import sqlite3
import os
import secrets
import uuid
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit
from dotenv import load_dotenv



load_dotenv()


app = Flask(__name__)
IS_RENDER = os.environ.get("RENDER", "").lower() == "true"
IS_PYTHONANYWHERE = os.environ.get("PYTHONANYWHERE", "").lower() == "1"
secret_key = os.environ.get("SECRET_KEY")
if (IS_RENDER or IS_PYTHONANYWHERE) and not secret_key:
    raise RuntimeError("SECRET_KEY must be configured in the hosting environment.")
app.secret_key = secret_key or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=IS_RENDER or IS_PYTHONANYWHERE
)
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024

def configured_path(environment_name, default_path):
    configured_path = os.environ.get(environment_name)
    if not configured_path:
        return default_path
    if os.path.isabs(configured_path):
        return configured_path
    return os.path.abspath(os.path.join(app.root_path, configured_path))

DB_PATH = configured_path("DB_PATH", os.path.join(app.root_path, "baba.db"))
AVATAR_UPLOAD_DIR = configured_path(
    "AVATAR_UPLOAD_DIR",
    os.path.join(app.root_path, "static", "uploads", "avatars")
)
UPLOAD_FOLDER = AVATAR_UPLOAD_DIR
POST_UPLOAD_FOLDER = os.path.join(app.root_path, "static", "uploads", "posts")
DEFAULT_AVATAR = "uploads/avatars/image.png"
POST_MEDIA_TYPES = {
    "png": ("image", "image/png"),
    "jpg": ("image", "image/jpeg"),
    "jpeg": ("image", "image/jpeg"),
    "webp": ("image", "image/webp"),
    "gif": ("image", "image/gif"),
    "mp4": ("video", "video/mp4"),
    "m4v": ("video", "video/mp4"),
    "mov": ("video", "video/quicktime"),
    "webm": ("video", "video/webm"),
}
MAX_POST_MEDIA_FILES = 4
MAX_POST_MEDIA_SIZE = 20 * 1024 * 1024

if IS_RENDER:
    app.logger.warning(
        "Render local storage may be ephemeral. SQLite (%s), avatars (%s), and "
        "post media (%s) need an external database, object storage such as "
        "Cloudflare R2, and backups for durable production data.",
        DB_PATH, AVATAR_UPLOAD_DIR, POST_UPLOAD_FOLDER
    )

def post_is_editable(created_at):
    created_at = datetime.fromisoformat(created_at)
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) < created_at + timedelta(hours=1)

app.jinja_env.globals["post_is_editable"] = post_is_editable

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn

def avatar_url(path):
    stored_path = (path or DEFAULT_AVATAR).replace("\\", "/")
    filename = stored_path.rsplit("/", 1)[-1]
    return url_for("avatar_file", filename=filename)

app.jinja_env.globals["avatar_url"] = avatar_url

def attach_replies(conn, post_rows):
    posts = attach_post_media(conn, post_rows)
    post_ids = list(dict.fromkeys(post["id"] for post in posts))
    replies_by_post = {post_id: [] for post_id in post_ids}

    for start in range(0, len(post_ids), 900):
        post_id_batch = post_ids[start:start + 900]
        placeholders = ", ".join("?" for _ in post_id_batch)
        replies = conn.execute(
            f"""SELECT replies.id, replies.post_id, replies.user_id,
                       replies.content, replies.created_at,
                       users.username,
                   users.is_verified AS is_verified,
                       users.profile_photo_path AS avatar_path
                FROM replies
                JOIN users ON replies.user_id = users.id
                WHERE replies.post_id IN ({placeholders})
                ORDER BY replies.created_at ASC, replies.id ASC""",
            post_id_batch
        ).fetchall()
        for reply in replies:
            replies_by_post[reply["post_id"]].append(dict(reply))

    for post in posts:
        post["replies"] = replies_by_post[post["id"]]
    return posts

def attach_post_media(conn, post_rows):
    posts = [dict(post) for post in post_rows]
    post_ids = list(dict.fromkeys(post["id"] for post in posts))
    media_by_post = {post_id: [] for post_id in post_ids}

    for start in range(0, len(post_ids), 900):
        post_id_batch = post_ids[start:start + 900]
        placeholders = ", ".join("?" for _ in post_id_batch)
        media_rows = conn.execute(
            f"""SELECT id, post_id, media_path, media_type, mime_type
                FROM post_media
                WHERE post_id IN ({placeholders})
                ORDER BY id ASC""",
            post_id_batch
        ).fetchall()
        for media in media_rows:
            media_by_post[media["post_id"]].append(dict(media))

    for post in posts:
        post["media"] = media_by_post[post["id"]]
    return posts

def attach_quoted_posts(conn, post_rows):
    posts = [dict(post) for post in post_rows]
    quoted_post_ids = list(dict.fromkeys(
        post["quoted_post_id"] for post in posts
        if post.get("quoted_post_id") is not None
    ))
    quoted_by_id = {}

    for start in range(0, len(quoted_post_ids), 900):
        id_batch = quoted_post_ids[start:start + 900]
        placeholders = ", ".join("?" for _ in id_batch)
        quoted_rows = conn.execute(
            f"""SELECT posts.id, posts.user_id, posts.content, posts.created_at,
                       users.name, users.username, users.is_verified,
                       users.profile_photo_path
                FROM posts
                JOIN users ON users.id = posts.user_id
                WHERE posts.id IN ({placeholders})""",
            id_batch
        ).fetchall()
        quoted_by_id.update({
            row["id"]: dict(row) for row in quoted_rows
        })

    quoted_posts = attach_post_media(conn, list(quoted_by_id.values()))
    quoted_by_id = {post["id"]: post for post in quoted_posts}
    for post in posts:
        post["quoted_post"] = quoted_by_id.get(post.get("quoted_post_id"))
    return posts

def create_notification(conn, recipient_id, actor_id, kind, post_id=None, message_id=None):
    if recipient_id == actor_id:
        return
    conn.execute("""
    INSERT INTO notifications (recipient_id, actor_id, kind, post_id, message_id)
    VALUES (?, ?, ?, ?, ?)""",
    (recipient_id, actor_id, kind, post_id, message_id))

def notify_mentions(conn, content, actor_id, post_id, kind):
    usernames = list(dict.fromkeys(
        match.casefold()
        for match in re.findall(r"(?<![\w@])@([A-Za-z0-9_.-]+)", content)
    ))
    for username in usernames:
        mentioned_user = conn.execute("""
        SELECT id FROM users
        WHERE username = ? COLLATE NOCASE""",
        (username,)).fetchone()
        if mentioned_user is not None:
            create_notification(
                conn, mentioned_user['id'], actor_id, kind, post_id=post_id
            )

def notification_rows(conn, recipient_id, limit, after_id=None):
    after_clause = ""
    order = "DESC"
    parameters = [recipient_id]
    if after_id is not None:
        after_clause = "AND notifications.id > ?"
        order = "ASC"
        parameters.append(after_id)
    parameters.append(limit)
    return conn.execute(f"""
    SELECT notifications.id, notifications.kind, notifications.post_id,
           notifications.message_id, notifications.created_at,
           notifications.read_at,
           actor.name AS actor_name, actor.username AS actor_username,
           actor.profile_photo_path AS actor_avatar,
           post_owner.username AS post_owner_username
    FROM notifications
    JOIN users AS actor ON actor.id = notifications.actor_id
    LEFT JOIN posts ON posts.id = notifications.post_id
    LEFT JOIN users AS post_owner ON post_owner.id = posts.user_id
    WHERE notifications.recipient_id = ?
    {after_clause}
    ORDER BY notifications.id {order}
    LIMIT ?""",
    parameters).fetchall()

def notification_payload(notification):
    descriptions = {
        "message": "sent you a message",
        "mention_post": "mentioned you in a post",
        "mention_reply": "mentioned you in a reply",
        "like": "liked your post",
        "repost": "reposted your post",
        "quote": "quoted your post"
    }
    return {
        "id": notification["id"],
        "kind": notification["kind"],
        "actor_name": notification["actor_name"],
        "actor_username": notification["actor_username"],
        "actor_avatar": notification["actor_avatar"] or DEFAULT_AVATAR,
        "text": "@{} {}".format(
            notification["actor_username"],
            descriptions.get(notification["kind"], "sent you a notification")
        ),
        "created_at": notification["created_at"],
        "read": notification["read_at"] is not None,
        "url": url_for(
            "open_notification",
            notification_id=notification["id"]
        )
    }

@app.context_processor
def notification_context():
    recipient_id = session.get("user_id")
    if recipient_id is None:
        return {
            "notifications": [],
            "notification_count": 0,
            "unread_message_count": 0,
            "notifications_latest_id": 0
        }

    conn = get_db()
    conn.execute("BEGIN")
    latest_id = conn.execute("""
    SELECT COALESCE(MAX(id), 0) FROM notifications
    WHERE recipient_id = ?""",
    (recipient_id,)).fetchone()[0]
    notification_count = conn.execute("""
    SELECT COUNT(*) FROM notifications
    WHERE recipient_id = ? AND read_at IS NULL""",
    (recipient_id,)).fetchone()[0]
    unread_message_count = conn.execute("""
    SELECT COUNT(*) FROM messages
    WHERE recipient_id = ? AND read_at IS NULL""",
    (recipient_id,)).fetchone()[0]
    rows = notification_rows(conn, recipient_id, 10)
    conn.commit()
    conn.close()
    return {
        "notifications": [notification_payload(row) for row in rows],
        "notification_count": notification_count,
        "unread_message_count": unread_message_count,
        "notifications_latest_id": latest_id
    }

def create_table():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    os.makedirs(POST_UPLOAD_FOLDER, exist_ok=True)
    conn = get_db()
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("""
    CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    username TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL,
    profile_photo_path TEXT NOT NULL DEFAULT 'uploads/avatars/image.png',
    bio TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    is_verified INTEGER NOT NULL DEFAULT 0 CHECK (is_verified IN (0, 1)))""")

    user_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(users)")
    }
    if "is_verified" not in user_columns:
        conn.execute("""
        ALTER TABLE users
        ADD COLUMN is_verified INTEGER NOT NULL DEFAULT 0
        CHECK (is_verified IN (0, 1))""")
        conn.execute("""
        UPDATE users
        SET is_verified = CASE
            WHEN username GLOB 'babafy_bot_*' THEN 0
            ELSE 1
        END""")

    conn.execute("""
    CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    quoted_post_id INTEGER REFERENCES posts(id) ON DELETE SET NULL,
    FOREIGN KEY (user_id) REFERENCES users(id))""")
    post_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(posts)")
    }
    if "quoted_post_id" not in post_columns:
        conn.execute("""
        ALTER TABLE posts
        ADD COLUMN quoted_post_id INTEGER REFERENCES posts(id) ON DELETE SET NULL""")
    conn.execute("""
    CREATE INDEX IF NOT EXISTS posts_user_created_id
    ON posts(user_id, created_at DESC, id DESC)""")
    conn.execute("""
    CREATE INDEX IF NOT EXISTS posts_quoted_post_id
    ON posts(quoted_post_id)""")

    conn.execute("""
    CREATE TABLE IF NOT EXISTS post_media (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL,
    media_path TEXT NOT NULL UNIQUE,
    media_type TEXT NOT NULL CHECK (media_type IN ('image', 'video')),
    mime_type TEXT NOT NULL,
    FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE)""")
    conn.execute("""
    CREATE INDEX IF NOT EXISTS post_media_post_id
    ON post_media(post_id, id)""")

    conn.execute("""
    CREATE TABLE IF NOT EXISTS follows(
    follower_id INTEGER NOT NULL,
    followed_id INTEGER NOT NULL,
    PRIMARY KEY(follower_id, followed_id),
    FOREIGN KEY(follower_id) REFERENCES users(id),
    FOREIGN KEY (followed_id) REFERENCES users(id),
    CHECK (followed_id != follower_id))""")

    conn.execute("""
    CREATE TABLE IF NOT EXISTS likes(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    post_id INTEGER NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, post_id))""")
    conn.execute("""
    CREATE INDEX IF NOT EXISTS likes_post_id
    ON likes(post_id)""")

    conn.execute("""
    CREATE TABLE IF NOT EXISTS replies(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE)""")
    conn.execute("""
    CREATE INDEX IF NOT EXISTS replies_post_created_id
    ON replies(post_id, created_at, id)""")

    conn.execute("""
    CREATE TABLE IF NOT EXISTS reposts(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    post_id INTEGER NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, post_id))""")
    conn.execute("""
    CREATE INDEX IF NOT EXISTS reposts_post_id
    ON reposts(post_id)""")

    conn.execute("""
    CREATE TABLE IF NOT EXISTS messages(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id INTEGER NOT NULL,
    recipient_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    read_at TEXT,
    FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (recipient_id) REFERENCES users(id) ON DELETE CASCADE,
    CHECK (sender_id != recipient_id))""")
    message_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(messages)")
    }
    if "read_at" not in message_columns:
        conn.execute("ALTER TABLE messages ADD COLUMN read_at TEXT")
        conn.execute("""
        UPDATE messages SET read_at = COALESCE(created_at, CURRENT_TIMESTAMP)
        WHERE read_at IS NULL""")
    conn.execute("""
    CREATE INDEX IF NOT EXISTS messages_sender_recipient_id
    ON messages(sender_id, recipient_id, id)""")
    conn.execute("""
    CREATE INDEX IF NOT EXISTS messages_recipient_sender_id
    ON messages(recipient_id, sender_id, id)""")
    conn.execute("""
    CREATE INDEX IF NOT EXISTS messages_recipient_read_id
    ON messages(recipient_id, read_at, id)""")

    conn.execute("""
    CREATE TABLE IF NOT EXISTS notifications(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipient_id INTEGER NOT NULL,
    actor_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    post_id INTEGER,
    message_id INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    read_at TEXT,
    FOREIGN KEY (recipient_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (actor_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE,
    FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE)""")
    conn.execute("""
    CREATE INDEX IF NOT EXISTS notifications_recipient_read_id
    ON notifications(recipient_id, read_at, id)""")
    conn.execute("""
    CREATE INDEX IF NOT EXISTS notifications_recipient_id
    ON notifications(recipient_id, id)""")

    conn.execute("""
    UPDATE users SET profile_photo_path = ?
    WHERE profile_photo_path IS NULL
       OR profile_photo_path = ''
       OR profile_photo_path = 'uploads/avatars/default.png'""",
    (DEFAULT_AVATAR,))

    conn.commit()
    conn.close()

@app.route('/')
def home():
    conn = get_db()
    current_user_id = session.get("user_id")
    posts = conn.execute(
        """SELECT feed.id, feed.user_id, feed.content, feed.created_at,
                  feed.quoted_post_id, feed.quote_count,
                  feed.username, feed.is_verified, feed.profile_photo_path,
                  feed.reposted_by_username, feed.reposted_at,
                  feed.like_count, feed.repost_count,
                  feed.user_has_liked, feed.user_has_reposted,
                  feed.reply_count
           FROM (
               SELECT posts.id, posts.user_id, posts.content, posts.created_at,
                      posts.quoted_post_id,
                      users.username, users.is_verified, users.profile_photo_path,
                      NULL AS reposted_by_username,
                      NULL AS reposted_at,
                      (SELECT COUNT(*) FROM likes
                       WHERE likes.post_id = posts.id) AS like_count,
                      (SELECT COUNT(*) FROM reposts
                       WHERE reposts.post_id = posts.id) AS repost_count,
                      (SELECT COUNT(*) FROM replies
                       WHERE replies.post_id = posts.id) AS reply_count,
                      (SELECT COUNT(*) FROM posts AS quotes
                       WHERE quotes.quoted_post_id = posts.id) AS quote_count,
                      EXISTS (
                          SELECT 1 FROM likes
                          WHERE likes.post_id = posts.id
                            AND likes.user_id = ?
                      ) AS user_has_liked,
                      EXISTS (
                          SELECT 1 FROM reposts
                          WHERE reposts.post_id = posts.id
                            AND reposts.user_id = ?
                      ) AS user_has_reposted,
                      posts.created_at AS feed_created_at
               FROM posts JOIN users ON posts.user_id = users.id

               UNION ALL

               SELECT posts.id, posts.user_id, posts.content, posts.created_at,
                      posts.quoted_post_id,
                      author.username, author.is_verified, author.profile_photo_path,
                      reposter.username AS reposted_by_username,
                      reposts.created_at AS reposted_at,
                      (SELECT COUNT(*) FROM likes
                       WHERE likes.post_id = posts.id) AS like_count,
                      (SELECT COUNT(*) FROM reposts
                       WHERE reposts.post_id = posts.id) AS repost_count,
                      (SELECT COUNT(*) FROM replies
                       WHERE replies.post_id = posts.id) AS reply_count,
                      (SELECT COUNT(*) FROM posts AS quotes
                       WHERE quotes.quoted_post_id = posts.id) AS quote_count,
                      EXISTS (
                          SELECT 1 FROM likes
                          WHERE likes.post_id = posts.id
                            AND likes.user_id = ?
                      ) AS user_has_liked,
                      EXISTS (
                          SELECT 1 FROM reposts
                          WHERE reposts.post_id = posts.id
                            AND reposts.user_id = ?
                      ) AS user_has_reposted,
                      reposts.created_at AS feed_created_at
               FROM reposts
               JOIN posts ON reposts.post_id = posts.id
               JOIN users AS author ON posts.user_id = author.id
               JOIN users AS reposter ON reposts.user_id = reposter.id
           ) AS feed
           ORDER BY feed.feed_created_at DESC, feed.reposted_at DESC, feed.id DESC""",
        (current_user_id, current_user_id, current_user_id, current_user_id)
    ).fetchall()
    posts = attach_quoted_posts(conn, attach_replies(conn, posts))
    current_user = None
    if session.get("user_id"):
        current_user = conn.execute(
            "SELECT profile_photo_path FROM users WHERE id = ?",
            (session["user_id"],)
        ).fetchone()
    conn.close()
    
    return render_template(
        "index.html",
        posts=posts,
        current_user_photo=(
            current_user["profile_photo_path"] if current_user else DEFAULT_AVATAR
        )
    )

ALLOWED_EXTENSIONS ={"png", "jpg", "jpeg", "webp"}
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS 


def has_valid_image_header(photo, extension):
    header = photo.stream.read(12)
    photo.stream.seek(0)
    if extension == "png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if extension in {"jpg", "jpeg"}:
        return header.startswith(b"\xff\xd8\xff")
    return header[:4] == b"RIFF" and header[8:12] == b"WEBP"

def has_valid_post_media_header(media, extension):
    header = media.stream.read(16)
    media.stream.seek(0)
    if extension == "png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if extension in {"jpg", "jpeg"}:
        return header.startswith(b"\xff\xd8\xff")
    if extension == "webp":
        return header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    if extension == "gif":
        return header.startswith((b"GIF87a", b"GIF89a"))
    if extension in {"mp4", "m4v", "mov"}:
        return len(header) >= 8 and header[4:8] == b"ftyp"
    if extension == "webm":
        return header.startswith(b"\x1a\x45\xdf\xa3")
    return False

def validate_post_media_uploads(media_files):
    selected = [media for media in media_files if media.filename]
    if len(selected) > MAX_POST_MEDIA_FILES:
        raise ValueError("Choose no more than four photos or videos per post.")

    validated = []
    for media in selected:
        extension = os.path.splitext(media.filename)[1].lstrip(".").lower()
        media_info = POST_MEDIA_TYPES.get(extension)
        if media_info is None:
            raise ValueError(
                "Use PNG, JPG, WebP, GIF, MP4, M4V, MOV, or WebM files."
            )

        content = media.stream.read(MAX_POST_MEDIA_SIZE + 1)
        media.stream.seek(0)
        if not content:
            raise ValueError("One of the selected files is empty.")
        if len(content) > MAX_POST_MEDIA_SIZE:
            raise ValueError("Each photo or video must be 20 MB or smaller.")
        if not has_valid_post_media_header(media, extension):
            raise ValueError(
                "One of the selected files is not a valid supported photo or video."
            )

        validated.append((media, extension, media_info[0], media_info[1]))

    return validated

def publish_post(
    user_id,
    quoted_post_id=None,
    quoted_post_owner_id=None,
    success_url=None
):
    content = request.form.get("content", "").strip()
    try:
        media_uploads = validate_post_media_uploads(
            request.files.getlist("media_files")
        )
    except ValueError as error:
        flash(str(error), "error")
        return redirect(success_url or url_for("home"))

    if not content and not media_uploads and quoted_post_id is None:
        flash("Write something or attach a photo or video before posting.", "error")
        return redirect(success_url or url_for("home"))

    saved_files = []
    conn = None
    try:
        os.makedirs(POST_UPLOAD_FOLDER, exist_ok=True)
        for media, extension, media_type, mime_type in media_uploads:
            filename = "{}.{}".format(uuid.uuid4().hex, extension)
            destination = os.path.join(POST_UPLOAD_FOLDER, filename)
            relative_path = "uploads/posts/{}".format(filename)
            saved_files.append((destination, relative_path, media_type, mime_type))
            media.save(destination)

        conn = get_db()
        result = conn.execute("""
        INSERT INTO posts (user_id, content, quoted_post_id)
        VALUES (?, ?, ?)""",
        (user_id, content, quoted_post_id))
        post_id = result.lastrowid
        conn.executemany("""
        INSERT INTO post_media (post_id, media_path, media_type, mime_type)
        VALUES (?, ?, ?, ?)""",
        [
            (post_id, relative_path, media_type, mime_type)
            for _, relative_path, media_type, mime_type in saved_files
        ])
        notify_mentions(conn, content, user_id, post_id, "mention_post")
        if quoted_post_id is not None:
            create_notification(
                conn, quoted_post_owner_id, user_id, "quote",
                post_id=quoted_post_id
            )
        conn.commit()
    except Exception:
        if conn is not None:
            conn.rollback()
        for destination, _, _, _ in saved_files:
            try:
                os.remove(destination)
            except FileNotFoundError:
                pass
            except OSError:
                app.logger.exception("Could not remove an uncommitted post upload.")
        raise
    finally:
        if conn is not None:
            conn.close()

    flash("Post published successfully!", "success")
    return redirect(success_url or url_for("home"))


@app.errorhandler(RequestEntityTooLarge)
def handle_large_upload(error):
    if session.get("username"):
        flash("The upload is too large. The maximum request size is 30 MB.", "error")
        if request.endpoint == "upload_profile_photo":
            return redirect(url_for("profile", username=session["username"]))
        return redirect(url_for("home"))
    return "The upload is too large. The maximum request size is 30 MB.", 413

@app.route('/register', methods = ["POST", "GET"])
def register():
    if request.method == 'POST':
        name = request.form.get('name')
        username = request.form.get('username')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')

        if password != confirm_password:
            flash('Passwords do not match!')
            return redirect(url_for('register'))

        hashed_password = generate_password_hash(password)
        conn =get_db()
        try:
            conn.execute("""
            INSERT INTO users (name, username, password, profile_photo_path, bio)
            VALUES(?, ?, ?, ?, ?)""",
                         (name, username, hashed_password, DEFAULT_AVATAR, ""))

            conn.commit()

            flash('Account created successfully!')
            return redirect (url_for('login'))

        except sqlite3.IntegrityError as error:
            if "UNIQUE constraint failed: users.username" in str(error):
                flash("Username already exists!", 'error')
            else:
                app.logger.exception("Could not create account due to a database constraint.")
                flash("Could not create account. Please try again.", "error")
            return redirect (url_for('register'))

        finally:
            conn.close()

    return render_template('register.html')
        
@app.route('/login', methods = ["POST", "GET"])
def login():
    if request.method == "POST":
        username = request.form.get('username')
        password = request.form.get('password')

        conn = get_db()
        user = conn.execute("""
        SELECT * FROM users WHERE username = ?""",
        (username, )).fetchone()
        conn.close()

        if user and check_password_hash(user['password'], password):
            session.clear()
            session['user_id'] = user['id']
            session['username'] = user['username']

            flash ("Login successful!", 'success')

            return redirect (url_for('home'))
        else:
            flash ("Invalid username or password")
            return redirect (url_for('login'))
    return render_template('login.html')

@app.route('/post', methods = ["GET", "POST"])
def create_post():
    if 'user_id' not in session:
        flash('Please login to post')
        return redirect(url_for('login'))
    return publish_post(session['user_id'])

@app.route('/post/<int:post_id>/reply', methods=["POST"])
def reply_to_post(post_id):
    json_response = wants_json_response()
    if 'user_id' not in session:
        if json_response:
            return jsonify({
                "error": "Authentication required.",
                "login_url": url_for("login")
            }), 401
        flash("Please log in to reply.", "error")
        return redirect(url_for('login'))

    content = request.form.get('content', '').strip()
    if not content:
        if json_response:
            return jsonify({"error": "Reply cannot be empty."}), 400
        flash("Reply cannot be empty.", "error")
        return redirect(request.referrer or url_for('home'))

    conn = get_db()
    post = conn.execute(
        "SELECT id FROM posts WHERE id = ?",
        (post_id,)
    ).fetchone()
    if post is None:
        conn.close()
        if json_response:
            return jsonify({"error": "Post not found."}), 404
        flash("Post not found.", "error")
        return redirect(request.referrer or url_for('home'))

    result = conn.execute(
        "INSERT INTO replies (post_id, user_id, content) VALUES (?, ?, ?)",
        (post_id, session['user_id'], content)
    )
    notify_mentions(
        conn, content, session['user_id'], post_id, "mention_reply"
    )
    if json_response:
        reply = conn.execute("""
        SELECT replies.id, replies.user_id, replies.content, replies.created_at,
               users.username, users.is_verified, users.profile_photo_path
        FROM replies
        JOIN users ON users.id = replies.user_id
        WHERE replies.id = ?""",
        (result.lastrowid,)).fetchone()
        reply_count = conn.execute(
            "SELECT COUNT(*) FROM replies WHERE post_id = ?",
            (post_id,)
        ).fetchone()[0]
    conn.commit()
    conn.close()
    if json_response:
        return jsonify({
            "reply": dict(reply),
            "reply_count": reply_count
        }), 201
    return redirect(request.referrer or url_for('home'))

@app.route('/reply/<int:reply_id>/delete', methods=["POST"])
def delete_reply(reply_id):
    user_id = session.get('user_id')
    if user_id is None:
        abort(403)

    conn = get_db()
    reply = conn.execute(
        "SELECT user_id FROM replies WHERE id = ?",
        (reply_id,)
    ).fetchone()
    if reply is None:
        conn.close()
        abort(404)
    if reply['user_id'] != user_id:
        conn.close()
        abort(403)

    conn.execute("DELETE FROM replies WHERE id = ?", (reply_id,))
    conn.commit()
    conn.close()
    return redirect(request.referrer or url_for('home'))

def social_action_state(conn, post_id, user_id):
    state = conn.execute("""
    SELECT
        (SELECT COUNT(*) FROM likes WHERE post_id = ?) AS like_count,
        (SELECT COUNT(*) FROM reposts WHERE post_id = ?) AS repost_count,
        EXISTS (
            SELECT 1 FROM likes WHERE post_id = ? AND user_id = ?
        ) AS user_has_liked,
        EXISTS (
            SELECT 1 FROM reposts WHERE post_id = ? AND user_id = ?
        ) AS user_has_reposted""",
    (post_id, post_id, post_id, user_id, post_id, user_id)).fetchone()
    return {
        "like_count": state["like_count"],
        "repost_count": state["repost_count"],
        "user_has_liked": bool(state["user_has_liked"]),
        "user_has_reposted": bool(state["user_has_reposted"])
    }

def wants_json_response():
    return "application/json" in request.headers.get("Accept", "")

def safe_internal_return_url(candidate, fallback):
    if not candidate:
        return fallback
    parsed = urlsplit(candidate)
    if parsed.scheme or parsed.netloc:
        if parsed.scheme not in {"http", "https"} or parsed.netloc != request.host:
            return fallback
    if (
        not parsed.path.startswith("/")
        or parsed.path.startswith("//")
        or "\\" in parsed.path
    ):
        return fallback
    return urlunsplit(("", "", parsed.path or "/", parsed.query, parsed.fragment))

@app.route('/post/<int:post_id>/like', methods=["POST"])
def like_post(post_id):
    if 'user_id' not in session:
        if wants_json_response():
            return jsonify({
                "error": "Authentication required.",
                "login_url": url_for('login')
            }), 401
        return redirect(url_for('login'))

    user_id = session['user_id']
    conn = get_db()
    post = conn.execute(
        "SELECT user_id FROM posts WHERE id = ?",
        (post_id,)
    ).fetchone()
    if post is None:
        conn.close()
        if wants_json_response():
            return jsonify({"error": "Post not found."}), 404
        flash("Post not found.", "error")
        return redirect(request.referrer or url_for('home'))

    like = conn.execute(
        "SELECT 1 FROM likes WHERE user_id = ? AND post_id = ?",
        (user_id, post_id)
    ).fetchone()

    if like:
        conn.execute(
            "DELETE FROM likes WHERE user_id = ? AND post_id = ?",
            (user_id, post_id)
        )
    else:
        conn.execute(
            "INSERT INTO likes (user_id, post_id) VALUES (?, ?)",
            (user_id, post_id)
        )
        create_notification(conn, post['user_id'], user_id, "like", post_id=post_id)

    conn.commit()
    state = social_action_state(conn, post_id, user_id)
    conn.close()
    if wants_json_response():
        return jsonify(state)
    return redirect(request.referrer or url_for('home'))

@app.route('/post/<int:post_id>/repost', methods=["POST"])
def repost_post(post_id):
    if 'user_id' not in session:
        if wants_json_response():
            return jsonify({
                "error": "Authentication required.",
                "login_url": url_for('login')
            }), 401
        return redirect(url_for('login'))

    user_id = session['user_id']
    conn = get_db()
    post = conn.execute(
        "SELECT user_id FROM posts WHERE id = ?",
        (post_id,)
    ).fetchone()

    if post is None:
        conn.close()
        if wants_json_response():
            return jsonify({"error": "Post not found."}), 404
        flash("Post not found.", "error")
        return redirect(request.referrer or url_for('home'))

    repost = conn.execute(
        "SELECT 1 FROM reposts WHERE user_id = ? AND post_id = ?",
        (user_id, post_id)
    ).fetchone()

    if repost:
        conn.execute(
            "DELETE FROM reposts WHERE user_id = ? AND post_id = ?",
            (user_id, post_id)
        )
    else:
        conn.execute(
            "INSERT INTO reposts (user_id, post_id) VALUES (?, ?)",
            (user_id, post_id)
        )
        create_notification(conn, post['user_id'], user_id, "repost", post_id=post_id)

    conn.commit()
    state = social_action_state(conn, post_id, user_id)
    conn.close()
    if wants_json_response():
        return jsonify(state)
    return redirect(request.referrer or url_for('home'))

@app.route("/post/<int:post_id>/quote", methods=["GET", "POST"])
def quote_post(post_id):
    user_id = session.get("user_id")
    if user_id is None:
        return redirect(url_for("login"))

    conn = get_db()
    quoted_post = conn.execute("""
    SELECT posts.id, posts.user_id, posts.content, posts.created_at,
           users.name, users.username, users.is_verified,
           users.profile_photo_path
    FROM posts
    JOIN users ON users.id = posts.user_id
    WHERE posts.id = ?""",
    (post_id,)).fetchone()
    if quoted_post is None:
        conn.close()
        flash("That post is no longer available to quote.", "error")
        return redirect(url_for("home"))

    if request.method == "POST":
        return_to = safe_internal_return_url(
            request.form.get("return_to"),
            url_for(
                "profile",
                username=quoted_post["username"],
                _anchor="post-{}".format(post_id)
            )
        )
        conn.close()
        return publish_post(
            user_id,
            quoted_post_id=post_id,
            quoted_post_owner_id=quoted_post["user_id"],
            success_url=return_to
        )

    quoted_post = attach_post_media(conn, [quoted_post])[0]
    current_user = conn.execute(
        "SELECT profile_photo_path FROM users WHERE id = ?",
        (user_id,)
    ).fetchone()
    return_to = safe_internal_return_url(
        request.referrer,
        url_for(
            "profile",
            username=quoted_post["username"],
            _anchor="post-{}".format(post_id)
        )
    )
    conn.close()
    return render_template(
        "quote_post.html",
        quoted_post=quoted_post,
        current_user_photo=current_user["profile_photo_path"],
        return_to=return_to,
        composer_action=url_for("quote_post", post_id=post_id),
        submit_label="Post quote"
    )

@app.route('/newpost', methods = ["GET", "POST"])
def post():
    if 'user_id' not in session:
        flash('Please login to post')
        return redirect(url_for('login'))
    if request.method =="POST":
        return publish_post(session['user_id'])

    conn = get_db()
    user = conn.execute(
        "SELECT name, profile_photo_path FROM users WHERE id = ?",
        (session['user_id'],)
    ).fetchone()
    conn.close()
    if user is None:
        session.clear()
        flash("Your account could not be found. Please log in again.", "error")
        return redirect(url_for('login'))
    return render_template('post.html', current_user=user)

@app.route('/delete/<int:post_id>', methods = ["POST"])
def delete_post(post_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn = get_db()
    media_paths = conn.execute("""
    SELECT post_media.media_path
    FROM post_media
    JOIN posts ON posts.id = post_media.post_id
    WHERE posts.id = ? AND posts.user_id = ?""",
    (post_id, session['user_id'])).fetchall()
    result = conn.execute("""
    DELETE FROM posts WHERE id = ? AND user_id = ?""",
    (post_id, session['user_id']))

    conn.commit()
    conn.close()

    if result.rowcount:
        upload_root = os.path.abspath(POST_UPLOAD_FOLDER)
        for media in media_paths:
            path = os.path.abspath(os.path.join(app.static_folder, media["media_path"]))
            if os.path.commonpath((upload_root, path)) != upload_root:
                app.logger.error("Refusing to remove media outside the post upload folder.")
                continue
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            except OSError:
                app.logger.exception("Could not remove deleted post media.")

    return redirect(url_for('home'))

@app.route('/edit/<int:post_id>', methods = ["POST", "GET"])
def edit_post(post_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn = get_db()
    post = conn.execute("""
    SELECT * FROM posts WHERE id = ? AND user_id =?""",
    (post_id, session['user_id'])).fetchone()

    
    if post is None:
        conn.close()
        flash('Post not found or unauthorized.')
        return redirect(url_for('home'))

    if not post_is_editable(post['created_at']):
        conn.close()
        flash('Posts can only be edited within one hour of being created.', 'error')
        return redirect(url_for('home'))

    if request.method == "POST":
        new_content = request.form.get('content', '').strip()
        if new_content:
            conn.execute("""
            UPDATE posts SET content = ? WHERE id = ? AND user_id = ?""",
            (new_content, post_id, session['user_id']))

            conn.commit()
        conn.close()
        return redirect(url_for('home'))
    conn.close()
    return render_template('edit_post.html', post = post)

@app.route('/user/<username>')
def profile(username):
    conn = get_db()
    user = conn.execute("""
    SELECT id, name, username, bio, profile_photo_path, created_at, is_verified
    FROM users WHERE username = ?""",
    (username,)).fetchone()

    if user is None:
        conn.close()
        flash('User not found')
        return redirect(url_for('home'))

    is_following = False
    if session.get('user_id') and session.get('user_id') != user['id']:
        follow = conn.execute("""
        SELECT 1 FROM follows WHERE follower_id =? AND followed_id = ?""",
        (session.get('user_id'), user['id'])).fetchone()

        is_following = follow is not None

    follower_count = conn.execute("""
    SELECT COUNT(*) AS count FROM follows WHERE followed_id = ?""",
    (user['id'],),).fetchone()[0]

    following_count = conn.execute("""
    SELECT COUNT (*) AS count FROM follows WHERE follower_id = ?""",
    (user['id'],),).fetchone()[0]

    current_user_id = session.get('user_id')
    posts = conn.execute("""
    SELECT feed.id, feed.user_id, feed.content, feed.created_at,
           feed.quoted_post_id, feed.quote_count,
           feed.username, feed.is_verified, feed.profile_photo_path,
           feed.reposted_by_username, feed.reposted_at,
           feed.like_count, feed.repost_count,
           feed.user_has_liked, feed.user_has_reposted,
           feed.reply_count
    FROM (
        SELECT posts.id, posts.user_id, posts.content, posts.created_at,
               posts.quoted_post_id,
               author.username, author.is_verified, author.profile_photo_path,
               NULL AS reposted_by_username,
               NULL AS reposted_at,
               (SELECT COUNT(*) FROM likes
                WHERE likes.post_id = posts.id) AS like_count,
               (SELECT COUNT(*) FROM reposts
                WHERE reposts.post_id = posts.id) AS repost_count,
               (SELECT COUNT(*) FROM replies
                WHERE replies.post_id = posts.id) AS reply_count,
               (SELECT COUNT(*) FROM posts AS quotes
                WHERE quotes.quoted_post_id = posts.id) AS quote_count,
               EXISTS (
                   SELECT 1 FROM likes
                   WHERE likes.post_id = posts.id
                     AND likes.user_id = ?
               ) AS user_has_liked,
               EXISTS (
                   SELECT 1 FROM reposts
                   WHERE reposts.post_id = posts.id
                     AND reposts.user_id = ?
               ) AS user_has_reposted,
               posts.created_at AS feed_created_at
        FROM posts
        JOIN users AS author ON posts.user_id = author.id
        WHERE posts.user_id = ?

        UNION ALL

        SELECT posts.id, posts.user_id, posts.content, posts.created_at,
               posts.quoted_post_id,
               author.username, author.is_verified, author.profile_photo_path,
               reposter.username AS reposted_by_username,
               reposts.created_at AS reposted_at,
               (SELECT COUNT(*) FROM likes
                WHERE likes.post_id = posts.id) AS like_count,
               (SELECT COUNT(*) FROM reposts
                WHERE reposts.post_id = posts.id) AS repost_count,
               (SELECT COUNT(*) FROM replies
                WHERE replies.post_id = posts.id) AS reply_count,
               (SELECT COUNT(*) FROM posts AS quotes
                WHERE quotes.quoted_post_id = posts.id) AS quote_count,
               EXISTS (
                   SELECT 1 FROM likes
                   WHERE likes.post_id = posts.id
                     AND likes.user_id = ?
               ) AS user_has_liked,
               EXISTS (
                   SELECT 1 FROM reposts
                   WHERE reposts.post_id = posts.id
                     AND reposts.user_id = ?
               ) AS user_has_reposted,
               reposts.created_at AS feed_created_at
        FROM reposts
        JOIN posts ON reposts.post_id = posts.id
        JOIN users AS author ON posts.user_id = author.id
        JOIN users AS reposter ON reposts.user_id = reposter.id
        WHERE reposts.user_id = ?
    ) AS feed
    ORDER BY feed.feed_created_at DESC, feed.reposted_at DESC, feed.id DESC""",
    (
        current_user_id, current_user_id, user['id'],
        current_user_id, current_user_id, user['id']
    )).fetchall()
    posts = attach_quoted_posts(conn, attach_replies(conn, posts))
    conn.close()

    return render_template('profile.html', user = user, posts = posts, is_following=is_following, follower_count=follower_count, following_count=following_count)

@app.route('/messages')
def messages():
    current_user_id = session.get('user_id')
    if current_user_id is None:
        return redirect(url_for('login'))

    conn = get_db()
    conversations = conn.execute("""
    SELECT counterpart.id AS user_id, counterpart.name, counterpart.username,
           counterpart.is_verified, counterpart.profile_photo_path,
           latest.content, latest.created_at
    FROM users AS counterpart
    JOIN messages AS latest
      ON latest.id = (
          SELECT message.id
          FROM messages AS message
          WHERE (message.sender_id = ? AND message.recipient_id = counterpart.id)
             OR (message.recipient_id = ? AND message.sender_id = counterpart.id)
          ORDER BY message.id DESC
          LIMIT 1
      )
    WHERE counterpart.id != ?
    ORDER BY latest.id DESC""",
    (current_user_id, current_user_id, current_user_id)).fetchall()
    conn.close()
    return render_template('messages.html', conversations=conversations)

@app.route('/notifications')
def notifications():
    recipient_id = session.get('user_id')
    if recipient_id is None:
        return redirect(url_for('login'))

    conn = get_db()
    rows = notification_rows(conn, recipient_id, 50)
    conn.close()
    return render_template(
        'notifications.html',
        notifications=[notification_payload(row) for row in rows]
    )

@app.route('/messages/<username>')
def message_thread(username):
    current_user_id = session.get('user_id')
    if current_user_id is None:
        return redirect(url_for('login'))

    conn = get_db()
    recipient = conn.execute("""
    SELECT id, name, username, profile_photo_path, is_verified
    FROM users WHERE username = ?""",
    (username,)).fetchone()
    if recipient is None:
        conn.close()
        abort(404)
    if recipient['id'] == current_user_id:
        conn.close()
        flash("You cannot message yourself.", "error")
        return redirect(url_for('profile', username=username))

    conn.execute("""
    UPDATE messages SET read_at = CURRENT_TIMESTAMP
    WHERE recipient_id = ? AND sender_id = ? AND read_at IS NULL""",
    (current_user_id, recipient['id']))
    conn.commit()

    latest_message_id = conn.execute("""
    SELECT COALESCE(MAX(id), 0) FROM messages
    WHERE (sender_id = ? AND recipient_id = ?)
       OR (sender_id = ? AND recipient_id = ?)""",
    (current_user_id, recipient['id'], recipient['id'], current_user_id)).fetchone()[0]
    messages = conn.execute("""
    SELECT message.id, message.sender_id, message.content, message.created_at,
           sender.username AS sender_username,
           sender.is_verified AS sender_is_verified,
           sender.profile_photo_path AS sender_avatar
    FROM messages AS message
    JOIN users AS sender ON sender.id = message.sender_id
    WHERE (message.sender_id = ? AND message.recipient_id = ?)
       OR (message.sender_id = ? AND message.recipient_id = ?)
    ORDER BY message.id DESC
    LIMIT 100""",
    (current_user_id, recipient['id'], recipient['id'], current_user_id)).fetchall()
    messages = list(reversed(messages))
    conn.close()
    return render_template(
        'message_thread.html',
        recipient=recipient,
        messages=messages,
        current_user_id=current_user_id,
        latest_message_id=latest_message_id
    )

@app.route('/messages/<username>/send', methods=['POST'])
def send_message(username):
    current_user_id = session.get('user_id')
    if current_user_id is None:
        return jsonify({"error": "Authentication required."}), 401

    content = request.form.get('content', '').strip()
    if not content:
        return jsonify({"error": "Message cannot be empty."}), 400
    if len(content) > 2000:
        return jsonify({"error": "Messages must be 2,000 characters or fewer."}), 400

    conn = get_db()
    recipient = conn.execute(
        "SELECT id FROM users WHERE username = ?",
        (username,)
    ).fetchone()
    if recipient is None:
        conn.close()
        return jsonify({"error": "User not found."}), 404
    if recipient['id'] == current_user_id:
        conn.close()
        return jsonify({"error": "You cannot message yourself."}), 400

    result = conn.execute("""
    INSERT INTO messages (sender_id, recipient_id, content)
    VALUES (?, ?, ?)""",
    (current_user_id, recipient['id'], content))
    create_notification(
        conn, recipient['id'], current_user_id, "message",
        message_id=result.lastrowid
    )
    message = conn.execute("""
    SELECT messages.id, messages.sender_id, messages.content, messages.created_at,
           users.username AS sender_username,
           users.is_verified AS sender_is_verified,
           users.profile_photo_path AS sender_avatar
    FROM messages
    JOIN users ON users.id = messages.sender_id
    WHERE messages.id = ?""",
    (result.lastrowid,)).fetchone()
    conn.commit()
    conn.close()
    return jsonify(dict(message)), 201

@app.route('/messages/<username>/events')
def message_events(username):
    current_user_id = session.get('user_id')
    if current_user_id is None:
        return jsonify({"error": "Authentication required."}), 401
    if request.headers.get("Accept", "").startswith("text/event-stream"):
        return Response(status=204)

    conn = get_db()
    recipient = conn.execute(
        "SELECT id FROM users WHERE username = ?",
        (username,)
    ).fetchone()
    conn.close()
    if recipient is None:
        abort(404)
    if recipient['id'] == current_user_id:
        abort(400)

    try:
        after_id = max(0, int(request.args.get('after', '0')))
    except ValueError:
        abort(400)
    conn = get_db()
    conn.execute("""
    UPDATE messages SET read_at = CURRENT_TIMESTAMP
    WHERE recipient_id = ? AND sender_id = ? AND read_at IS NULL""",
    (current_user_id, recipient['id']))
    messages = conn.execute("""
    SELECT messages.id, messages.sender_id, messages.content, messages.created_at,
           users.username AS sender_username,
           users.is_verified AS sender_is_verified,
           users.profile_photo_path AS sender_avatar
    FROM messages
    JOIN users ON users.id = messages.sender_id
    WHERE messages.id > ?
      AND ((messages.sender_id = ? AND messages.recipient_id = ?)
        OR (messages.sender_id = ? AND messages.recipient_id = ?))
    ORDER BY messages.id ASC
    LIMIT 100""",
    (after_id, current_user_id, recipient['id'], recipient['id'], current_user_id)
    ).fetchall()
    unread_message_count = conn.execute("""
    SELECT COUNT(*) FROM messages
    WHERE recipient_id = ? AND read_at IS NULL""",
    (current_user_id,)).fetchone()[0]
    conn.commit()
    conn.close()
    return jsonify({
        "messages": [dict(message) for message in messages],
        "unread_message_count": unread_message_count
    })

@app.route('/notifications/events')
def notification_events():
    recipient_id = session.get('user_id')
    if recipient_id is None:
        return jsonify({"error": "Authentication required."}), 401
    if request.headers.get("Accept", "").startswith("text/event-stream"):
        return Response(status=204)

    try:
        after_id = max(0, int(request.args.get('after', '0')))
    except ValueError:
        abort(400)

    conn = get_db()
    notifications = notification_rows(conn, recipient_id, 100, after_id)
    unread_count = conn.execute("""
    SELECT COUNT(*) FROM notifications
    WHERE recipient_id = ? AND read_at IS NULL""",
    (recipient_id,)).fetchone()[0]
    unread_message_count = conn.execute("""
    SELECT COUNT(*) FROM messages
    WHERE recipient_id = ? AND read_at IS NULL""",
    (recipient_id,)).fetchone()[0]
    conn.close()
    return jsonify({
        "notifications": [
            notification_payload(notification) for notification in notifications
        ],
        "unread_count": unread_count,
        "unread_message_count": unread_message_count
    })

@app.route('/notifications/<int:notification_id>/open')
def open_notification(notification_id):
    recipient_id = session.get('user_id')
    if recipient_id is None:
        return redirect(url_for('login'))

    conn = get_db()
    notification = conn.execute("""
    SELECT notifications.id, notifications.kind, notifications.post_id,
           actor.username AS actor_username,
           post_owner.username AS post_owner_username
    FROM notifications
    JOIN users AS actor ON actor.id = notifications.actor_id
    LEFT JOIN posts ON posts.id = notifications.post_id
    LEFT JOIN users AS post_owner ON post_owner.id = posts.user_id
    WHERE notifications.id = ? AND notifications.recipient_id = ?""",
    (notification_id, recipient_id)).fetchone()
    if notification is None:
        conn.close()
        abort(404)

    conn.execute("""
    UPDATE notifications SET read_at = CURRENT_TIMESTAMP
    WHERE id = ? AND recipient_id = ? AND read_at IS NULL""",
    (notification_id, recipient_id))
    conn.commit()
    conn.close()

    if notification['kind'] == "message":
        return redirect(url_for(
            'message_thread', username=notification['actor_username']
        ))
    target_username = (
        notification['post_owner_username'] or notification['actor_username']
    )
    target_url = url_for('profile', username=target_username)
    if notification['post_id'] is not None:
        target_url += "#post-{}".format(notification['post_id'])
    return redirect(target_url)

@app.route('/notifications/read-all', methods=['POST'])
def mark_all_notifications_read():
    recipient_id = session.get('user_id')
    if recipient_id is None:
        return jsonify({"error": "Authentication required."}), 401

    conn = get_db()
    conn.execute("""
    UPDATE notifications SET read_at = CURRENT_TIMESTAMP
    WHERE recipient_id = ? AND read_at IS NULL""",
    (recipient_id,))
    unread_message_count = conn.execute("""
    SELECT COUNT(*) FROM messages
    WHERE recipient_id = ? AND read_at IS NULL""",
    (recipient_id,)).fetchone()[0]
    conn.commit()
    conn.close()
    return jsonify({
        "unread_count": 0,
        "unread_message_count": unread_message_count
    })


@app.route("/uploads/avatars/<path:filename>")
def avatar_file(filename):
    upload_directory = AVATAR_UPLOAD_DIR
    if (
        filename == "image.png"
        and not os.path.isfile(os.path.join(upload_directory, filename))
    ):
        upload_directory = os.path.join(
            app.root_path, "static", "uploads", "avatars"
        )
    return send_from_directory(upload_directory, filename)

@app.route("/profile/photo", methods=["POST"])
def upload_profile_photo():
    if not session.get("user_id"):
        flash("Please log in to update your profile photo.", "error")
        return redirect(url_for("login"))

    photo = request.files.get("profile_photo")
    if photo is None or not photo.filename:
        flash("Choose a photo to upload.", "error")
        return redirect(url_for("profile", username=session["username"]))

    if not allowed_file(photo.filename):
        flash("Choose a PNG, JPG, JPEG, or WebP image.", "error")
        return redirect(url_for("profile", username=session["username"]))

    extension = photo.filename.rsplit(".", 1)[1].lower()
    if not has_valid_image_header(photo, extension):
        flash("The selected file is not a valid supported image.", "error")
        return redirect(url_for("profile", username=session["username"]))

    filename = f"{uuid.uuid4().hex}.{extension}"
    photo_path = os.path.join(AVATAR_UPLOAD_DIR, filename)
    photo.save(photo_path)
    relative_path = f"uploads/avatars/{filename}"

    conn = get_db()
    result = conn.execute(
        "UPDATE users SET profile_photo_path = ? WHERE id = ?",
        (relative_path, session["user_id"])
    )
    conn.commit()
    conn.close()

    if result.rowcount == 0:
        os.remove(photo_path)
        session.clear()
        flash("Your account could not be found. Please log in again.", "error")
        return redirect(url_for("login"))

    flash("Profile photo updated successfully.", "success")
    return redirect(url_for("profile", username=session["username"]))

@app.route('/profile-picture', defaults={'user_id': None})
@app.route('/profile-picture/<int:user_id>')
def profile_picture(user_id=None):
    if user_id is None:
        user_id = session.get("user_id")
        if user_id is None:
            flash("Open a profile to view its picture.", "error")
            return redirect(url_for("home"))

    conn = get_db()
    user = conn.execute("""
    SELECT id, username, profile_photo_path FROM users WHERE id = ?""",
    (user_id,)).fetchone()
    conn.close()   

    if user is None:
        flash("User not found.", "error")
        return redirect(url_for("home"))

    return render_template("profile_picture.html", user=user)

@app.route('/follow', methods = ["POST"])
def follow_user():
    if "user_id" not in session:
        flash("Login first to perform the actions")
        return redirect (url_for('login'))
    target_user_id = request.form.get("target_user_id", type=int)
    follower_id = session['user_id']
    if follower_id == target_user_id:
        flash('You cannot follow yourself!')
        return redirect(url_for('home'))

    conn = get_db()
    target = conn.execute("""
    SELECT username FROM users WHERE id = ?""",
    (target_user_id,),).fetchone()


    if target is None:
        conn.close()
        flash ('User not found')
        return redirect(url_for('home'))

    
    conn.execute("""
    INSERT OR IGNORE INTO follows (follower_id, followed_id) VALUES (?, ?)""",
    (follower_id, target_user_id))

    conn.commit()
    conn.close()
    flash(f"you have followed {target['username']}")

    return redirect(url_for('profile', username= target['username']))

@app.route('/unfollow', methods = ["POST"])
def unfollow_user():
    if 'user_id' not in session:
        flash ('Please login to perform this action')
        return redirect(url_for('login'))

    target_user_id = request.form.get('target_user_id', type=int)

    follower_id = session['user_id']
    conn = get_db()
    target = conn.execute("""
    SELECT username FROM users WHERE id = ?""",
    (target_user_id,)).fetchone()

    if target is None:
        conn.close()
        flash("User cannot be found")
        return redirect(url_for('home'))

    conn.execute("""
    DELETE FROM follows WHERE follower_id = ? AND followed_id = ?""",
    (follower_id, target_user_id),)

    conn.commit()
    conn.close()
    flash (f"You have unfollowed {target['username']}")
    return redirect(url_for('profile', username = target['username']))


@app.route('/search')
def search():
    query = request.args.get("q", "").strip()
    users = []
    posts = []

    if query:
        pattern = f"%{query}%"
        conn = get_db()
        users = conn.execute("""
        SELECT name, username, is_verified FROM users
        WHERE name LIKE ? OR username LIKE ? ORDER BY username""",
        (pattern, pattern)).fetchall()


        posts = conn.execute("""
        SELECT posts.id, posts.user_id, posts.created_at, posts.content,
               posts.quoted_post_id,
               users.username, users.name, users.is_verified FROM posts
        JOIN users ON posts.user_id = users.id WHERE posts.content LIKE ? OR
        users.name LIKE ? OR users.username LIKE ? ORDER BY posts.id DESC""", (pattern, pattern, pattern)).fetchall()

        posts = attach_quoted_posts(conn, attach_post_media(conn, posts))
        conn.close()

    return render_template('search.html', query=query, users = users, posts = posts)

@app.route('/api/mention-users')
def mention_users():
    if not session.get("user_id"):
        return jsonify({"error": "Authentication required"}), 401

    query = request.args.get("q", "").strip()
    pattern = f"{query}%"
    conn = get_db()
    users = conn.execute("""
    SELECT name, username FROM users
    WHERE username LIKE ? OR name LIKE ?
    ORDER BY username LIMIT 8""", (pattern, pattern)).fetchall()
    conn.close()
    return jsonify([
        {"name": user["name"], "username": user["username"]}
        for user in users
    ])

@app.route('/bio', methods = ["POST", "GET"])
def bio():
    current_user_id = session.get('user_id')
    if not current_user_id:
        return redirect(url_for('login'))

    conn = get_db()
    if request.method == "POST":
        bio_text = request.form.get('bio', '').strip()
        conn.execute("""
        UPDATE users SET bio=? WHERE id = ? """,
        (bio_text, current_user_id))
        conn.commit()
        conn.close()
        flash("Profile updated successfully!", "success")
        return redirect(url_for('profile', username=session['username']))

    user = conn.execute(
        "SELECT bio FROM users WHERE id = ?",
        (current_user_id,)
    ).fetchone()
    conn.close()
    if user is None:
        session.clear()
        flash("Your account could not be found. Please log in again.", "error")
        return redirect(url_for('login'))
    return render_template('bio.html', bio=user['bio'])

@app.route("/settings", methods=["GET", "POST"])
def account_settings():
    current_user_id = session.get("user_id")
    if current_user_id is None:
        return redirect(url_for("login"))

    conn = get_db()
    user = conn.execute(
        "SELECT name, username FROM users WHERE id = ?",
        (current_user_id,)
    ).fetchone()
    if user is None:
        conn.close()
        session.clear()
        flash("Your account could not be found. Please log in again.", "error")
        return redirect(url_for("login"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        username = request.form.get("username", "").strip()
        if not name or len(name) > 80:
            conn.close()
            flash("Name must be between 1 and 80 characters.", "error")
            return redirect(url_for("account_settings"))
        if len(username) > 30 or (
            username != user["username"]
            and not re.fullmatch(r"[A-Za-z0-9_.-]{3,30}", username)
        ):
            conn.close()
            flash(
                "Username must be 3–30 characters using letters, numbers, dots, underscores, or hyphens.",
                "error"
            )
            return redirect(url_for("account_settings"))

        duplicate = conn.execute("""
        SELECT 1 FROM users
        WHERE username = ? COLLATE NOCASE AND id != ?""",
        (username, current_user_id)).fetchone()
        if duplicate is not None:
            conn.close()
            flash("That username is already in use.", "error")
            return redirect(url_for("account_settings"))

        try:
            conn.execute(
                "UPDATE users SET name = ?, username = ? WHERE id = ?",
                (name, username, current_user_id)
            )
            conn.commit()
        except sqlite3.IntegrityError:
            conn.rollback()
            conn.close()
            app.logger.exception("Could not update account settings.")
            flash("Could not update your account. Please try again.", "error")
            return redirect(url_for("account_settings"))

        conn.close()
        session["username"] = username
        flash("Account settings updated.", "success")
        return redirect(url_for("profile", username=username))

    conn.close()
    return render_template("account_settings.html", user=user)

@app.route('/followers/<int:user_id>')
def followers(user_id):
    current_user_id = session.get('user_id')
    if not current_user_id:
        return redirect(url_for('login'))

    conn = get_db()
    rows = conn.execute("""
    SELECT users.name, users.username FROM follows 
    JOIN users ON users.id = follows.follower_id WHERE follows.followed_id = ? 
    ORDER BY users.username""", (user_id,)).fetchall()
    conn.close()
    return render_template("followers.html", followers=rows)

@app.route('/following/<int:user_id>')
def following(user_id):
    current_user_id = session.get('user_id')
    if not current_user_id:
        return redirect(url_for('login'))
    conn = get_db()
    rows = conn.execute("""
    SELECT users.id, users.name, users.username FROM follows 
    JOIN users ON users.id=follows.followed_id WHERE follows.follower_id = ? 
    ORDER BY users.username""", (user_id, )).fetchall()
    conn.close()
    return render_template("following.html", following=rows)


@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out successfully!', 'success')
    return redirect(url_for('home'))

create_table()
if __name__ == '__main__':
    debug_enabled = (
        not IS_RENDER
        and os.environ.get("FLASK_DEBUG", "").lower() in {"1", "true", "yes"}
    )
    app.run(debug=debug_enabled)
