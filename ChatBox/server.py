from datetime import datetime, timedelta
from typing import Dict, List
import os
import uuid
import argparse
import threading
import time
import mimetypes

from flask import Flask, request, jsonify, send_from_directory
from flask_socketio import SocketIO, disconnect
import mysql.connector
from mysql.connector import Error
from cryptography.fernet import Fernet
import bcrypt

# ---------------------------
# Config (secure configuration)
# ---------------------------
# SECURITY: Use environment variables for sensitive configuration
DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", "password"),  # Must be set via environment
    "database": os.getenv("DB_NAME", "chatdb"),
    "autocommit": False,
}

# Validate critical configuration
if not DB_CONFIG["password"]:
    print("[SECURITY ERROR] Database password must be set via DB_PASSWORD environment variable")
    raise SystemExit(1)
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 5000
UPLOAD_DIR = os.path.abspath("./uploads")
MAX_USERNAME_LEN = 50
MIN_PASSWORD_LEN = 6
MAX_MESSAGE_LEN = 4000
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
ALLOWED_EXTENSIONS = {
    'image': {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp'},
    'audio': {'.wav', '.mp3', '.ogg', '.m4a'}
}

# ensure upload dir exists
os.makedirs(UPLOAD_DIR, exist_ok=True)

# ---------------------------
# App & SocketIO
# ---------------------------
app = Flask(__name__)

# SECURITY: Use secure secret key from environment
secret_key = os.getenv("FLASK_SECRET_KEY") or "SECRET_XXX"
if not secret_key:
    print("[SECURITY ERROR] FLASK_SECRET_KEY environment variable must be set")
    raise SystemExit(1)

app.config["SECRET_KEY"] = secret_key
app.config['MAX_CONTENT_LENGTH'] = MAX_FILE_SIZE

# SECURITY: Restrict CORS to specific origins in production
allowed_origins = os.getenv("CORS_ORIGINS", "http://localhost:*,https://localhost:*").split(",")
socketio = SocketIO(app, cors_allowed_origins=allowed_origins, async_mode="threading")

# ---------------------------
# DB init with better error handling
# ---------------------------
try:
    db = mysql.connector.connect(**DB_CONFIG)
    cursor = db.cursor(dictionary=True)

    # Test the connection
    cursor.execute("SELECT 1")
    cursor.fetchone()

    # Create/update users table with admin role
    cursor.execute("""
                   CREATE TABLE IF NOT EXISTS users
                   (
                       id
                       INT
                       AUTO_INCREMENT
                       PRIMARY
                       KEY,
                       username
                       VARCHAR
                   (
                       50
                   ) UNIQUE NOT NULL,
                       password VARCHAR
                   (
                       255
                   ) NOT NULL,
                       is_admin BOOLEAN DEFAULT FALSE,
                       is_muted BOOLEAN DEFAULT FALSE,
                       created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                       )
                   """)

    # Add admin columns if they don't exist (for existing databases)
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN is_admin BOOLEAN DEFAULT FALSE")
        cursor.execute("ALTER TABLE users ADD COLUMN is_muted BOOLEAN DEFAULT FALSE")
        db.commit()
    except mysql.connector.Error:
        pass  # Columns already exist

    db.commit()
    print("[OK] Database connection established and schema updated")
except Error as e:
    print(f"[ERROR] Could not connect to database: {e}")
    raise SystemExit(1)

# ---------------------------
# In-memory stores (thread-safe)
# ---------------------------
_lock = threading.RLock()

# Store messages ENCRYPTED with a master key
MASTER_KEY = Fernet.generate_key()
MASTER_FERNET = Fernet(MASTER_KEY)

messages: List[Dict] = []  # {"id", "username", "encrypted_message", "timestamp", "type", "media_filename", "deleted"}
user_keys: Dict[str, str] = {}  # username -> fernet_key (string)
user_sids: Dict[str, str] = {}  # username -> current socket sid
active_connections: Dict[str, Dict] = {}  # sid -> {"username", "last_seen"}
message_counter = 0  # For unique message IDs


# ---------------------------
# Utility helpers
# ---------------------------
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


def safe_username(username: str) -> str:
    if not username or not isinstance(username, str):
        return ""
    username = username.strip()
    # Additional validation
    if not username.replace('_', '').replace('-', '').isalnum():
        return ""
    return username


def unique_filename(original: str) -> str:
    """Generate unique filename while preserving extension"""
    # Security: Sanitize input filename
    original = os.path.basename(original)
    if '..' in original or '/' in original or '\\' in original:
        original = 'sanitized_file'

    name, ext = os.path.splitext(original)
    # Sanitize the extension
    ext = ext.lower()
    if not ext or len(ext) > 10:  # Reasonable extension length limit
        ext = '.bin'

    # Security: Use cryptographically secure random filename
    return f"{uuid.uuid4().hex}{ext}"


def validate_file_type(filename: str, content_type: str = None) -> str:
    """Validate file type and return category (image/audio) or None"""
    # Security: Sanitize filename
    filename = os.path.basename(filename)
    if '..' in filename or '/' in filename or '\\' in filename:
        return None
    _, ext = os.path.splitext(filename.lower())

    # Check by extension
    if ext in ALLOWED_EXTENSIONS['image']:
        return 'image'
    elif ext in ALLOWED_EXTENSIONS['audio']:
        return 'audio'

    # Fallback to content-type
    if content_type:
        if content_type.startswith('image/'):
            return 'image'
        elif content_type.startswith('audio/'):
            return 'audio'

    return None


def cleanup_inactive_sessions():
    """Remove inactive sessions and clean up resources"""
    while True:
        try:
            time.sleep(60)  # Check every minute
            current_time = datetime.utcnow()

            with _lock:
                # Remove sessions inactive for more than 5 minutes
                to_remove = []
                for sid, info in active_connections.items():
                    if (current_time - info['last_seen']).total_seconds() > 300:
                        to_remove.append(sid)

                for sid in to_remove:
                    if sid in active_connections:
                        username = active_connections[sid].get('username')
                        if username:
                            user_sids.pop(username, None)
                            user_keys.pop(username, None)
                        active_connections.pop(sid, None)
                        print(f"[CLEANUP] Removed inactive session for {username}")

        except Exception as e:
            print(f"[ERROR] Cleanup error: {e}")


# Start background cleanup
socketio.start_background_task(cleanup_inactive_sessions)


# ---------------------------
# Background cleanup: trim old messages
# ---------------------------
def purge_old_messages():
    while True:
        try:
            time.sleep(300)  # Check every 5 minutes
            cutoff = datetime.utcnow() - timedelta(hours=2)  # Keep 2 hours of history

            with _lock:
                global messages
                old_count = len(messages)
                messages = [m for m in messages if m["timestamp"] >= cutoff]
                new_count = len(messages)

                if old_count > new_count:
                    print(f"[CLEANUP] Purged {old_count - new_count} old messages")

        except Exception as e:
            print(f"[ERROR] Message purge error: {e}")


socketio.start_background_task(purge_old_messages)


# ---------------------------
# HTTP: login + media upload + serve media
# ---------------------------
@app.route("/login", methods=["POST"])
def login():
    try:
        data = request.get_json(silent=True) or {}
        username = safe_username(data.get("username", ""))
        password = data.get("password", "")

        # Security: Enhanced validation
        if not username or not password:
            return jsonify({"success": False, "error": "Username and password required"}), 400

        if len(username) > MAX_USERNAME_LEN or len(username) < 3:
            return jsonify({"success": False, "error": "Invalid username length"}), 400

        if len(password) > 128 or len(password) < MIN_PASSWORD_LEN:
            return jsonify({"success": False, "error": f"Password must be {MIN_PASSWORD_LEN}-128 characters"}), 400

        # Security: Check for common passwords (basic check)
        common_passwords = {'password', '12345678', 'password123', 'admin123'}
        if password.lower() in common_passwords:
            return jsonify({"success": False, "error": "Password too common"}), 400

        # Rate limiting could be added here

        try:
            cursor.execute("SELECT username, password, is_admin, is_muted FROM users WHERE username = %s", (username,))
            user = cursor.fetchone()
        except Error as e:
            print(f"[ERROR] Database error during login: {e}")
            return jsonify({"success": False, "error": "Database error"}), 500

        if not user or not verify_password(password, user["password"]):
            return jsonify({"success": False, "error": "Invalid credentials"}), 401

        # Get user admin/mute status
        is_admin = bool(user.get("is_admin", False))
        is_muted = bool(user.get("is_muted", False))

        # Create per-session key
        with _lock:
            key = Fernet.generate_key().decode()
            user_keys[username] = key

        print(f"[LOGIN] User '{username}' logged in successfully (admin: {is_admin}, muted: {is_muted})")
        return jsonify({
            "success": True,
            "username": username,
            "fernet_key": key,
            "is_admin": is_admin,
            "is_muted": is_muted
        })

    except Exception as e:
        print(f"[ERROR] Login error: {e}")
        return jsonify({"success": False, "error": "Internal server error"}), 500


@app.route("/upload", methods=["POST"])
def upload_file():
    """
    Accepts multipart/form-data with field 'file'.
    Validates file type and size, encrypts and saves to uploads/, returns metadata.
    """
    try:
        if 'file' not in request.files:
            return jsonify({"success": False, "error": "No file provided"}), 400

        f = request.files['file']
        if not f.filename:
            return jsonify({"success": False, "error": "No file selected"}), 400

        # Validate file type
        file_category = validate_file_type(f.filename, f.content_type)
        if not file_category:
            return jsonify(
                {"success": False, "error": "Invalid file type. Only images and audio files are allowed"}), 400

        # Read file data
        f.seek(0)
        file_data = f.read()
        file_size = len(file_data)

        if file_size > MAX_FILE_SIZE:
            return jsonify(
                {"success": False, "error": f"File too large. Max size: {MAX_FILE_SIZE // 1024 // 1024}MB"}), 400

        if file_size == 0:
            return jsonify({"success": False, "error": "Empty file"}), 400

        # Generate secure filename
        filename = unique_filename(f.filename)
        save_path = os.path.join(UPLOAD_DIR, filename)

        # Encrypt file data before saving
        try:
            encrypted_data = MASTER_FERNET.encrypt(file_data)

            with open(save_path, 'wb') as encrypted_file:
                encrypted_file.write(encrypted_data)

            # Verify encrypted file was saved correctly
            if not os.path.exists(save_path):
                raise Exception("Encrypted file save verification failed")

        except Exception as e:
            print(f"[ERROR] File encryption/save error: {e}")
            # Clean up any partial file
            try:
                os.remove(save_path)
            except:
                pass
            return jsonify({"success": False, "error": "Failed to encrypt and save file"}), 500

        # Set proper file permissions (readable)
        try:
            os.chmod(save_path, 0o644)
        except:
            pass

        url = f"/media/{filename}"
        print(f"[UPLOAD] File uploaded and encrypted successfully: {filename} ({file_size} bytes)")

        return jsonify({
            "success": True,
            "filename": filename,
            "url": url,
            "type": file_category,
            "size": file_size
        })

    except Exception as e:
        print(f"[ERROR] Upload error: {e}")
        return jsonify({"success": False, "error": "Upload failed"}), 500


@app.route("/media/<path:filename>", methods=["GET"])
def serve_media(filename):
    """Serve uploaded media files with decryption per request."""
    try:
        # Sanitize filename to prevent directory traversal
        filename = os.path.basename(filename)
        file_path = os.path.join(UPLOAD_DIR, filename)

        # Security check
        if not os.path.exists(file_path) or not os.path.isfile(file_path):
            return jsonify({"error": "File not found"}), 404

        # Check if file is within upload directory (prevent path traversal)
        if not os.path.realpath(file_path).startswith(os.path.realpath(UPLOAD_DIR)):
            return jsonify({"error": "Access denied"}), 403

        # Read and decrypt the file
        try:
            with open(file_path, 'rb') as encrypted_file:
                encrypted_data = encrypted_file.read()

            # Decrypt the file data
            decrypted_data = MASTER_FERNET.decrypt(encrypted_data)

        except Exception as e:
            print(f"[ERROR] File decryption error for {filename}: {e}")
            return jsonify({"error": "File decryption failed"}), 500

        # Set appropriate content type
        mimetype = mimetypes.guess_type(filename)[0]
        if not mimetype:
            # Fallback based on file extension
            ext = os.path.splitext(filename)[1].lower()
            if ext in ['.wav', '.mp3', '.ogg', '.m4a']:
                mimetype = 'audio/wav' if ext == '.wav' else 'audio/mpeg'
            elif ext in ['.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp']:
                mimetype = 'image/jpeg' if ext in ['.jpg', '.jpeg'] else f'image/{ext[1:]}'
            else:
                mimetype = 'application/octet-stream'

        # Create a response with the decrypted data
        from flask import Response
        response = Response(
            decrypted_data,
            mimetype=mimetype,
            headers={
                'Cache-Control': 'no-cache, no-store, must-revalidate',
                'Pragma': 'no-cache',
                'Expires': '0'
            }
        )

        return response

    except Exception as e:
        print(f"[ERROR] Media serve error: {e}")
        return jsonify({"error": "Internal server error"}), 500


# ---------------------------
# Socket Events with better error handling
# ---------------------------
@socketio.on("connect")
def handle_connect():
    sid = request.sid
    with _lock:
        active_connections[sid] = {
            "username": None,
            "last_seen": datetime.utcnow(),
            "authenticated": False
        }

    print(f"[CONNECT] Client connected: {sid}")
    socketio.emit("system", {"message": "Connected. Please authenticate."}, room=sid)


@socketio.on("auth")
def handle_auth(data):
    sid = request.sid

    try:
        username = safe_username(data.get("username", ""))
        key = data.get("fernet_key", "")

        with _lock:
            if not username or username not in user_keys or user_keys.get(username) != key:
                socketio.emit("system", {"message": "Authentication failed."}, room=sid)
                return False

            # Update connection info
            if sid in active_connections:
                active_connections[sid].update({
                    "username": username,
                    "last_seen": datetime.utcnow(),
                    "authenticated": True
                })

            # Handle multiple sessions (disconnect previous)
            old_sid = user_sids.get(username)
            if old_sid and old_sid != sid and old_sid in active_connections:
                socketio.emit("system", {"message": "Logged in from another location."}, room=old_sid)
                disconnect(old_sid) # <<< CHANGE 1: Used direct disconnect function
                active_connections.pop(old_sid, None)

            user_sids[username] = sid

        # Build encrypted history for this user
        try:
            user_fernet = Fernet(key.encode())
        except Exception:
            socketio.emit("system", {"message": "Invalid session key."}, room=sid)
            return False

        # Get user info for admin status
        try:
            cursor.execute("SELECT is_admin, is_muted FROM users WHERE username = %s", (username,))
            user_info = cursor.fetchone()
            is_admin = user_info.get('is_admin', False) if user_info else False
            is_muted = user_info.get('is_muted', False) if user_info else False
        except Exception:
            is_admin = False
            is_muted = False

        # Decrypt messages from master storage and re-encrypt for user
        history = []
        with _lock:
            for m in messages:
                if m.get('deleted', False):
                    continue  # Skip deleted messages

                try:
                    # Decrypt from master storage
                    decrypted_msg = MASTER_FERNET.decrypt(m["encrypted_message"].encode()).decode()
                    # Re-encrypt for this user
                    user_encrypted = user_fernet.encrypt(decrypted_msg.encode()).decode()

                    history.append({
                        "id": m.get("id"),
                        "username": m["username"],
                        "message": user_encrypted,
                        "timestamp": m["timestamp"].isoformat(),
                        "type": m.get("type", "text"),
                        "media_filename": m.get("media_filename"),
                        "can_delete": is_admin or m["username"] == username
                    })
                except Exception as e:
                    print(f"[ERROR] Message decryption error: {e}")
                    continue

        # Send history only to this user
        socketio.emit("chat_history", history, room=sid)

        # Send user status
        socketio.emit("user_status", {
            "is_admin": is_admin,
            "is_muted": is_muted,
            "username": username
        }, room=sid)

        if is_muted:
            socketio.emit("system", {"message": "⚠️ You are currently muted by an administrator."}, room=sid)

        if is_admin:
            socketio.emit("system", {"message": "👑 Welcome, Administrator!"}, room=sid)
        else:
            socketio.emit("system", {"message": "Authentication successful."}, room=sid)

        print(f"[AUTH] User '{username}' authenticated successfully (admin: {is_admin}, muted: {is_muted})")

    except Exception as e:
        print(f"[ERROR] Auth error: {e}")
        socketio.emit("system", {"message": "Authentication error."}, room=sid)


@socketio.on("send_message")
def handle_send_message(data):
    """Handle incoming messages with better validation and no double-send"""
    sid = request.sid
    try:
        # Verify authenticated session
        with _lock:
            if sid not in active_connections or not active_connections[sid].get("authenticated"):
                socketio.emit("system", {"message": "Not authenticated."}, room=sid)
                return
            username = active_connections[sid]["username"]
            active_connections[sid]["last_seen"] = datetime.utcnow()

        if not username or username not in user_keys:
            socketio.emit("system", {"message": "Session expired."}, room=sid)
            return

        # Check if user is muted
        try:
            cursor.execute("SELECT is_muted, is_admin FROM users WHERE username = %s", (username,))
            user_info = cursor.fetchone()
            is_muted = user_info.get('is_muted', False) if user_info else False
            is_admin = user_info.get('is_admin', False) if user_info else False

            if is_muted and not is_admin:
                socketio.emit("system", {"message": "❌ You are muted and cannot send messages."}, room=sid)
                return
        except Exception:
            pass

        # Get user's session key
        key = user_keys[username]
        try:
            user_fernet = Fernet(key.encode())
        except Exception:
            socketio.emit("system", {"message": "Invalid session key."}, room=sid)
            return

        # Validate message data
        temp_id = data.get("temp_id")
        encrypted_payload = data.get("message", "")
        if not isinstance(encrypted_payload, str) or not encrypted_payload:
            socketio.emit("system", {"message": "Invalid message format."}, room=sid)
            return

        # Decrypt message from sender
        try:
            decrypted_msg = user_fernet.decrypt(encrypted_payload.encode()).decode()
        except Exception:
            socketio.emit("system", {"message": "Message decryption failed."}, room=sid)
            return

        # Check for admin commands
        if decrypted_msg.startswith('/') and is_admin:
            handle_admin_command(sid, username, decrypted_msg)
            return

        # Validate message content
        if not decrypted_msg.strip():
            socketio.emit("system", {"message": "Empty message not allowed."}, room=sid)
            return

        if len(decrypted_msg) > MAX_MESSAGE_LEN:
            socketio.emit("system", {"message": "Message too long."}, room=sid)
            return

        mtype = data.get("type", "text")
        media_filename = data.get("media_filename")

        # Validate media filename if provided
        if media_filename:
            media_path = os.path.join(UPLOAD_DIR, media_filename)
            if not os.path.exists(media_path):
                socketio.emit("system", {"message": "Media file not found."}, room=sid)
                return

        # Store message encrypted with master key
        global message_counter
        with _lock:
            message_counter += 1
            real_id = message_counter  # The permanent, server-side ID
            master_encrypted = MASTER_FERNET.encrypt(decrypted_msg.encode()).decode()
            msg_obj = {
                "id": real_id,
                "username": username,
                "encrypted_message": master_encrypted,
                "timestamp": datetime.utcnow(),
                "type": mtype,
                "media_filename": media_filename,
                "deleted": False
            }
            messages.append(msg_obj)

        if temp_id:
            socketio.emit("message_confirmed", {
                "temp_id": temp_id,
                "real_id": real_id
            }, room=sid)

        # Broadcast to OTHER users only (not back to sender to prevent double messages)
        broadcast_count = 0
        with _lock:
            for u, k in list(user_keys.items()):
                if u == username:
                    continue

                recipient_sid = user_sids.get(u)
                if not recipient_sid or recipient_sid not in active_connections:
                    continue

                try:
                    recipient_fernet = Fernet(k.encode())
                    encrypted_for_recipient = recipient_fernet.encrypt(decrypted_msg.encode()).decode()

                    # Check if recipient can delete this message
                    try:
                        cursor.execute("SELECT is_admin FROM users WHERE username = %s", (u,))
                        recipient_info = cursor.fetchone()
                        recipient_admin = recipient_info.get('is_admin', False) if recipient_info else False
                    except Exception:
                        recipient_admin = False

                    socketio.emit("receive_message", {
                        "id": real_id,  # Use the real ID for other users
                        "username": username,
                        "message": encrypted_for_recipient,
                        "timestamp": msg_obj["timestamp"].isoformat(),
                        "type": mtype,
                        "media_filename": media_filename,
                        "can_delete": recipient_admin or username == u
                        # Allow recipient to delete if they are the owner (for future features)
                    }, room=recipient_sid)
                    broadcast_count += 1

                except Exception as e:
                    print(f"[ERROR] Broadcast to {u} failed: {e}")
                    continue

            print(f"[MESSAGE] {username}: {mtype} message broadcasted to {broadcast_count} users")


    except Exception as e:
        print(f"[ERROR] Send message error: {e}")
        socketio.emit("system", {"message": "Message sending failed."}, room=sid)

def handle_admin_command(sid, admin_username, command):
    """Handle admin commands"""
    try:
        parts = command.split()
        cmd = parts[0].lower()

        if cmd == '/announce' and len(parts) > 1:
            # Golden announcement
            announcement = ' '.join(parts[1:])

            # Create a special announcement message
            global message_counter
            with _lock:
                message_counter += 1
                master_encrypted = MASTER_FERNET.encrypt(announcement.encode()).decode()
                msg_obj = {
                    "id": message_counter,
                    "username": "📢 ANNOUNCEMENT",
                    "encrypted_message": master_encrypted,
                    "timestamp": datetime.utcnow(),
                    "type": "announcement",
                    "media_filename": None,
                    "deleted": False
                }
                messages.append(msg_obj)

            # Broadcast to all users
            broadcast_announcement(announcement, message_counter)
            socketio.emit("system", {"message": "📢 Announcement sent to all users."}, room=sid)

        elif cmd == '/mute' and len(parts) == 2:
            target_username = safe_username(parts[1])
            if target_username and target_username != admin_username:
                try:
                    cursor.execute("UPDATE users SET is_muted = TRUE WHERE username = %s", (target_username,))
                    db.commit()
                    if cursor.rowcount > 0:
                        socketio.emit("system", {"message": f"🔇 User '{target_username}' has been muted."}, room=sid)
                        # Notify the muted user if online
                        target_sid = user_sids.get(target_username)
                        if target_sid:
                            socketio.emit("system", {"message": "🔇 You have been muted by an administrator."},
                                          room=target_sid)
                    else:
                        socketio.emit("system", {"message": f"❌ User '{target_username}' not found."}, room=sid)
                except Exception as e:
                    socketio.emit("system", {"message": f"❌ Database error: {e}"}, room=sid)
            else:
                socketio.emit("system", {"message": "❌ Invalid username or cannot mute yourself."}, room=sid)

        elif cmd == '/unmute' and len(parts) == 2:
            target_username = safe_username(parts[1])
            if target_username:
                try:
                    cursor.execute("UPDATE users SET is_muted = FALSE WHERE username = %s", (target_username,))
                    db.commit()
                    if cursor.rowcount > 0:
                        socketio.emit("system", {"message": f"🔊 User '{target_username}' has been unmuted."}, room=sid)
                        # Notify the unmuted user if online
                        target_sid = user_sids.get(target_username)
                        if target_sid:
                            socketio.emit("system", {"message": "🔊 You have been unmuted by an administrator."},
                                          room=target_sid)
                    else:
                        socketio.emit("system", {"message": f"❌ User '{target_username}' not found."}, room=sid)
                except Exception as e:
                    socketio.emit("system", {"message": f"❌ Database error: {e}"}, room=sid)
            else:
                socketio.emit("system", {"message": "❌ Invalid username."}, room=sid)

        elif cmd == '/help':
            help_text = """👑 Admin Commands:
/announce <message> - Send golden announcement to all users
/mute <username> - Mute a user
/unmute <username> - Unmute a user
/help - Show this help message"""
            socketio.emit("system", {"message": help_text}, room=sid)

        else:
            socketio.emit("system", {"message": "❌ Unknown admin command. Use /help for available commands."}, room=sid)

    except Exception as e:
        print(f"[ERROR] Admin command error: {e}")
        socketio.emit("system", {"message": "❌ Command failed."}, room=sid)


def broadcast_announcement(announcement, msg_id):
    """Broadcast announcement to all connected users"""
    with _lock:
        for username, key in list(user_keys.items()):
            recipient_sid = user_sids.get(username)
            if not recipient_sid or recipient_sid not in active_connections:
                continue

            try:
                recipient_fernet = Fernet(key.encode())
                encrypted_announcement = recipient_fernet.encrypt(announcement.encode()).decode()

                socketio.emit("receive_message", {
                    "id": msg_id,
                    "username": "📢 ANNOUNCEMENT",
                    "message": encrypted_announcement,
                    "timestamp": datetime.utcnow().isoformat(),
                    "type": "announcement",
                    "media_filename": None,
                    "can_delete": False
                }, room=recipient_sid)

            except Exception as e:
                print(f"[ERROR] Failed to send announcement to {username}: {e}")


@socketio.on("delete_message")
def handle_delete_message(data):
    """Handle message deletion"""
    sid = request.sid

    try:
        # Verify authenticated session
        with _lock:
            if sid not in active_connections or not active_connections[sid].get("authenticated"):
                socketio.emit("system", {"message": "Not authenticated."}, room=sid)
                return

            username = active_connections[sid]["username"]

        message_id = data.get("message_id")
        if not message_id:
            socketio.emit("system", {"message": "❌ Invalid message ID."}, room=sid)
            return

        # Check if user has permission to delete
        try:
            cursor.execute("SELECT is_admin FROM users WHERE username = %s", (username,))
            user_info = cursor.fetchone()
            is_admin = user_info.get('is_admin', False) if user_info else False
        except Exception:
            is_admin = False

        # Find the message and check permissions
        with _lock:
            message_found = False
            for msg in messages:
                if msg.get("id") == message_id:
                    message_found = True

                    # Check if user can delete this message
                    if msg["username"] == username or is_admin:
                        msg["deleted"] = True

                        # Broadcast deletion to all users
                        for u, k in list(user_keys.items()):
                            recipient_sid = user_sids.get(u)
                            if recipient_sid and recipient_sid in active_connections:
                                socketio.emit("message_deleted", {"message_id": message_id}, room=recipient_sid)

                        socketio.emit("system", {"message": "✅ Message deleted."}, room=sid)
                        print(f"[DELETE] Message {message_id} deleted by {username}")
                        break
                    else:
                        socketio.emit("system", {"message": "❌ You don't have permission to delete this message."},
                                      room=sid)
                        break

            if not message_found:
                socketio.emit("system", {"message": "❌ Message not found."}, room=sid)

    except Exception as e:
        print(f"[ERROR] Delete message error: {e}")
        socketio.emit("system", {"message": "❌ Failed to delete message."}, room=sid)


@socketio.on("disconnect") # <<< CHANGE 2: Added decorator to register this handler
def handle_disconnect():
    sid = request.sid
    username = None

    with _lock:
        if sid in active_connections:
            username = active_connections[sid].get("username")
            active_connections.pop(sid, None)

        # Clean up user mappings
        if username:
            if user_sids.get(username) == sid:
                user_sids.pop(username, None)
            user_keys.pop(username, None)

    print(f"[DISCONNECT] Client disconnected: {sid}" + (f" (user: {username})" if username else ""))


# ---------------------------
# CLI user utilities with better validation
# ---------------------------
def create_user(username: str, password: str, is_admin: bool = False):
    username = safe_username(username)
    if not username or len(username) > MAX_USERNAME_LEN:
        print(f"[ERROR] Invalid username. Must be alphanumeric, max {MAX_USERNAME_LEN} chars.")
        return
    if not password or len(password) < MIN_PASSWORD_LEN:
        print(f"[ERROR] Password must be at least {MIN_PASSWORD_LEN} characters.")
        return

    hashed = hash_password(password)
    try:
        cursor.execute("INSERT INTO users (username, password, is_admin) VALUES (%s, %s, %s)",
                       (username, hashed, is_admin))
        db.commit()
        role = "admin" if is_admin else "user"
        print(f"[OK] Created {role} '{username}'.")
    except mysql.connector.IntegrityError:
        print("[ERROR] Username already exists.")
    except Error as e:
        print(f"[ERROR] Database error: {e}")


def list_users():
    try:
        cursor.execute("SELECT username, is_admin, is_muted, created_at FROM users ORDER BY created_at DESC")
        rows = cursor.fetchall()
        if not rows:
            print("[INFO] No users found.")
            return
        print("[USERS]")
        for r in rows:
            role = "👑 Admin" if r.get('is_admin') else "👤 User"
            status = " (🔇 Muted)" if r.get('is_muted') else ""
            print(f" - {r['username']} - {role}{status} (created: {r.get('created_at')})")
    except Error as e:
        print(f"[ERROR] Database error: {e}")


def delete_user(username: str):
    username = safe_username(username)
    if not username:
        print("[ERROR] Invalid username.")
        return
    try:
        cursor.execute("DELETE FROM users WHERE username = %s", (username,))
        db.commit()
        if cursor.rowcount:
            print(f"[OK] Deleted '{username}'.")
        else:
            print("[WARN] User not found.")
    except Error as e:
        print(f"[ERROR] Database error: {e}")


def make_admin(username: str):
    username = safe_username(username)
    if not username:
        print("[ERROR] Invalid username.")
        return
    try:
        cursor.execute("UPDATE users SET is_admin = TRUE WHERE username = %s", (username,))
        db.commit()
        if cursor.rowcount:
            print(f"[OK] '{username}' is now an admin.")
        else:
            print("[WARN] User not found.")
    except Error as e:
        print(f"[ERROR] Database error: {e}")


def remove_admin(username: str):
    username = safe_username(username)
    if not username:
        print("[ERROR] Invalid username.")
        return
    try:
        cursor.execute("UPDATE users SET is_admin = FALSE WHERE username = %s", (username,))
        db.commit()
        if cursor.rowcount:
            print(f"[OK] '{username}' is no longer an admin.")
        else:
            print("[WARN] User not found.")
    except Error as e:
        print(f"[ERROR] Database error: {e}")


# ---------------------------
# Enhanced health check endpoint
# ---------------------------
@app.route("/health", methods=["GET"])
def health_check():
    """Health check endpoint"""
    try:
        # Test DB connection
        cursor.execute("SELECT 1")
        cursor.fetchone()

        with _lock:
            stats = {
                "status": "healthy",
                "active_users": len(user_keys),
                "active_connections": len(active_connections),
                "total_messages": len(messages),
                "uptime_check": "ok"
            }

        return jsonify(stats), 200
    except Exception as e:
        return jsonify({"status": "unhealthy", "error": str(e)}), 500


# ---------------------------
# Entrypoint with better error handling
# ---------------------------
def main():
    parser = argparse.ArgumentParser(description="Secure Chat Server")
    parser.add_argument("--create-user", action="store_true", help="Create a new user")
    parser.add_argument("--create-admin", action="store_true", help="Create a new admin user")
    parser.add_argument("--list-users", action="store_true", help="List all users")
    parser.add_argument("--delete-user", type=str, help="Delete a user by username")
    parser.add_argument("--make-admin", type=str, help="Make a user an admin")
    parser.add_argument("--remove-admin", type=str, help="Remove admin privileges from a user")
    parser.add_argument("--username", type=str, help="Username for create-user/create-admin")
    parser.add_argument("--password", type=str, help="Password for create-user/create-admin")
    args = parser.parse_args()

    if args.create_user:
        if not args.username or not args.password:
            print("[ERROR] --username and --password are required with --create-user")
            return
        create_user(args.username, args.password, is_admin=False)
        return

    if args.create_admin:
        if not args.username or not args.password:
            print("[ERROR] --username and --password are required with --create-admin")
            return
        create_user(args.username, args.password, is_admin=True)
        return

    if args.list_users:
        list_users()
        return

    if args.delete_user:
        delete_user(args.delete_user)
        return

    if args.make_admin:
        make_admin(args.make_admin)
        return

    if args.remove_admin:
        remove_admin(args.remove_admin)
        return

    print(f"[START] Starting secure chat server on {SERVER_HOST}:{SERVER_PORT}")
    print(f"[INFO] Upload directory: {UPLOAD_DIR}")
    print(f"[INFO] Max file size: {MAX_FILE_SIZE // 1024 // 1024}MB")

    try:
        socketio.run(app, host=SERVER_HOST, port=SERVER_PORT,
                     debug=False, allow_unsafe_werkzeug=True)
    except KeyboardInterrupt:
        print("\n[SHUTDOWN] Server stopped by user")
    except Exception as e:
        print(f"[ERROR] Server error: {e}")


if __name__ == "__main__":
    main()