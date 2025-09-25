"""
ChatBox - Modern Secure Encrypted Chat Server
=============================================
A robust, scalable chat server with end-to-end encryption
Built with Flask and Socket.IO with modern architecture
"""

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import os
import uuid
import argparse
import threading
import time
import mimetypes
import logging
from pathlib import Path
import json
from collections import defaultdict

from flask import Flask, request, jsonify, send_from_directory
from flask_socketio import SocketIO, disconnect, emit
import mysql.connector
from mysql.connector import Error
from cryptography.fernet import Fernet
import bcrypt

from config import Config

# Setup logging
Config.setup_logging()
logger = logging.getLogger(__name__)

class DatabaseManager:
    """Database connection and operations manager"""

    def __init__(self):
        self.connection = None
        self.cursor = None
        self._lock = threading.RLock()  # Add thread safety
        self._connect()

    def _connect(self):
        """Establish database connection"""
        try:
            self.connection = mysql.connector.connect(**Config.DB_CONFIG)
            self.cursor = self.connection.cursor(dictionary=True)

            # Test connection
            self.cursor.execute("SELECT 1")
            self.cursor.fetchone()

            # Initialize schema
            self._initialize_schema()

            logger.info("Database connection established successfully")

        except Error as e:
            logger.error(f"Database connection failed: {e}")
            raise SystemExit(1)

    def _initialize_schema(self):
        """Create and update database schema"""
        try:
            # Users table
            self.cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    username VARCHAR(50) UNIQUE NOT NULL,
                    password VARCHAR(255) NOT NULL,
                    is_admin BOOLEAN DEFAULT FALSE,
                    is_muted BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_login TIMESTAMP NULL,
                    login_attempts INT DEFAULT 0,
                    locked_until TIMESTAMP NULL
                )
            """)

            # Messages table (for persistent storage)
            self.cursor.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    username VARCHAR(50) NOT NULL,
                    message TEXT NOT NULL,
                    message_type ENUM('text', 'image', 'voice', 'announcement') DEFAULT 'text',
                    media_filename VARCHAR(255) NULL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    deleted BOOLEAN DEFAULT FALSE,
                    INDEX idx_timestamp (timestamp),
                    INDEX idx_username (username),
                    INDEX idx_deleted (deleted)
                )
            """)

            # Sessions table for security
            self.cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_sessions (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    username VARCHAR(50) NOT NULL,
                    session_id VARCHAR(255) NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    expires_at TIMESTAMP NOT NULL,
                    ip_address VARCHAR(45),
                    user_agent TEXT,
                    INDEX idx_session_id (session_id),
                    INDEX idx_username (username),
                    INDEX idx_expires (expires_at)
                )
            """)

            # Add new columns if they don't exist (for existing databases)
            self._add_missing_columns()

            self.connection.commit()
            logger.info("Database schema initialized successfully")

        except Error as e:
            logger.error(f"Schema initialization failed: {e}")
            self.connection.rollback()
            raise

    def _add_missing_columns(self):
        """Add missing columns to existing tables"""
        try:
            # Check and add columns to users table
            self.cursor.execute("DESCRIBE users")
            columns = {row['Field'] for row in self.cursor.fetchall()}

            if 'last_login' not in columns:
                self.cursor.execute("ALTER TABLE users ADD COLUMN last_login TIMESTAMP NULL")
            if 'login_attempts' not in columns:
                self.cursor.execute("ALTER TABLE users ADD COLUMN login_attempts INT DEFAULT 0")
            if 'locked_until' not in columns:
                self.cursor.execute("ALTER TABLE users ADD COLUMN locked_until TIMESTAMP NULL")
            if 'is_muted' not in columns:
                self.cursor.execute("ALTER TABLE users ADD COLUMN is_muted BOOLEAN DEFAULT FALSE")

        except Error:
            pass  # Columns may already exist

    def execute_query(self, query: str, params: tuple = None, fetch: bool = False):
        """Execute a database query safely with thread protection"""
        with self._lock:
            try:
                if params:
                    self.cursor.execute(query, params)
                else:
                    self.cursor.execute(query)

                if fetch:
                    return self.cursor.fetchall()

                self.connection.commit()
                return self.cursor.rowcount

            except Error as e:
                logger.error(f"Database query error: {e}")
                if self.connection:
                    self.connection.rollback()
                raise

    def close(self):
        """Close database connection"""
        if self.cursor:
            self.cursor.close()
        if self.connection:
            self.connection.close()

class SecurityManager:
    """Security operations and rate limiting"""

    def __init__(self):
        self.rate_limits = defaultdict(list)  # IP -> list of timestamps
        self.failed_logins = defaultdict(int)  # IP -> count
        self.blocked_ips = defaultdict(float)  # IP -> unblock_time

    def hash_password(self, password: str) -> str:
        """Hash a password securely"""
        return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    def verify_password(self, password: str, hashed: str) -> bool:
        """Verify a password against its hash"""
        try:
            return bcrypt.checkpw(password.encode(), hashed.encode())
        except Exception as e:
            logger.warning(f"Password verification error: {e}")
            return False

    def validate_username(self, username: str) -> bool:
        """Validate username format and content"""
        if not username or not isinstance(username, str):
            return False

        username = username.strip()

        # Length check
        if len(username) < 3 or len(username) > Config.MAX_USERNAME_LEN:
            return False

        # Character validation (alphanumeric, underscore, hyphen)
        if not username.replace('_', '').replace('-', '').isalnum():
            return False

        # Reserved names
        reserved = {'admin', 'system', 'bot', 'chatbox', 'server', 'null', 'undefined'}
        if username.lower() in reserved:
            return False

        return True

    def validate_password(self, password: str) -> tuple[bool, str]:
        """Validate password strength"""
        if not password or len(password) < Config.MIN_PASSWORD_LEN:
            return False, f"Password must be at least {Config.MIN_PASSWORD_LEN} characters"

        if len(password) > 128:
            return False, "Password too long"

        # Check for common passwords
        common_passwords = {
            'password', '12345678', 'password123', 'admin123',
            'qwerty123', 'letmein', 'welcome123'
        }
        if password.lower() in common_passwords:
            return False, "Password is too common"

        return True, ""

    def check_rate_limit(self, ip: str) -> bool:
        """Check if IP is rate limited"""
        if not Config.RATE_LIMIT_ENABLED:
            return True

        # Check if IP is blocked
        if ip in self.blocked_ips:
            if time.time() < self.blocked_ips[ip]:
                return False
            else:
                del self.blocked_ips[ip]

        # Clean old entries
        cutoff = time.time() - Config.RATE_LIMIT_WINDOW
        self.rate_limits[ip] = [t for t in self.rate_limits[ip] if t > cutoff]

        # Check rate limit
        if len(self.rate_limits[ip]) >= Config.RATE_LIMIT_REQUESTS:
            # Block IP for 15 minutes
            self.blocked_ips[ip] = time.time() + (15 * 60)
            logger.warning(f"IP {ip} blocked for rate limiting")
            return False

        # Add current request
        self.rate_limits[ip].append(time.time())
        return True

    def validate_file_type(self, filename: str, content_type: str = None) -> Optional[str]:
        """Validate uploaded file type"""
        # Sanitize filename
        filename = os.path.basename(filename)
        if '..' in filename or '/' in filename or '\\' in filename:
            return None

        _, ext = os.path.splitext(filename.lower())

        # Check by extension
        for category, extensions in Config.ALLOWED_EXTENSIONS.items():
            if ext in extensions:
                return category

        # Fallback to content-type
        if content_type:
            if content_type.startswith('image/'):
                return 'image'
            elif content_type.startswith('audio/'):
                return 'audio'

        return None

    def generate_secure_filename(self, original: str) -> str:
        """Generate a secure, unique filename"""
        original = os.path.basename(original)
        if '..' in original or '/' in original or '\\' in original:
            original = 'sanitized_file'

        name, ext = os.path.splitext(original)
        ext = ext.lower()

        # Validate extension
        if not ext or len(ext) > 10:
            ext = '.bin'

        return f"{uuid.uuid4().hex}{ext}"

class MessageManager:
    """Message storage and retrieval"""

    def __init__(self, db: DatabaseManager):
        self.db = db
        self.master_key = Fernet.generate_key()
        self.master_fernet = Fernet(self.master_key)
        self.message_counter = 0
        self._lock = threading.RLock()

        # In-memory cache for recent messages
        self.recent_messages: List[Dict[str, Any]] = []

        # Clear cache on startup to ensure compatibility with new encryption format
        self._clear_message_cache()

        # Clear old messages that use incompatible encryption format
        self._clear_old_messages()

    def _clear_message_cache(self):
        """Clear the in-memory message cache and reset message counter"""
        with self._lock:
            self.recent_messages.clear()
            self.message_counter = 0
            logger.info("Message cache cleared and counter reset")

    def _load_recent_from_database(self, limit: int = 50):
        """Load recent messages from database into cache"""
        try:
            # Get recent messages from database
            messages = self.db.execute_query(
                """SELECT id, username, message, message_type, media_filename, timestamp, deleted
                   FROM messages
                   WHERE deleted = FALSE
                   ORDER BY timestamp DESC
                   LIMIT %s""",
                (limit,),
                fetch=True
            )

            if not messages:
                logger.info("No messages found in database")
                return

            # Convert to cache format (reverse order to get chronological)
            for msg in reversed(messages):
                cache_message = {
                    "id": msg["id"],
                    "username": msg["username"],
                    "message": msg["message"],  # This is master-encrypted from database
                    "message_type": msg["message_type"],
                    "media_filename": msg["media_filename"],
                    "timestamp": msg["timestamp"].isoformat() if hasattr(msg["timestamp"], 'isoformat') else str(msg["timestamp"]),
                    "deleted": msg["deleted"]
                }
                self.recent_messages.append(cache_message)

            # Update message counter to highest ID
            if messages:
                self.message_counter = max(msg["id"] for msg in messages)

            logger.info(f"Loaded {len(messages)} messages from database into cache")

        except Exception as e:
            logger.error(f"Failed to load messages from database: {e}")

    def _clear_old_messages(self):
        """Clear old messages with incompatible encryption format"""
        try:
            # Count existing messages first
            count_result = self.db.execute_query(
                "SELECT COUNT(*) as count FROM messages",
                fetch=True
            )
            old_count = count_result[0]["count"] if count_result else 0

            if old_count > 0:
                # Clear all messages to start fresh with new encryption format
                self.db.execute_query("DELETE FROM messages")
                logger.info(f"Cleared {old_count} old messages with incompatible encryption format")
            else:
                logger.info("No old messages to clear")

        except Exception as e:
            logger.error(f"Failed to clear old messages: {e}")

    def add_message(self, username: str, encrypted_content: str, message_type: str = "text",
                   media_filename: str = None) -> int:
        """Add a new message"""
        with self._lock:
            self.message_counter += 1
            message_id = self.message_counter

            # Store in database
            try:
                # Encrypt for database storage
                db_encrypted = self.master_fernet.encrypt(encrypted_content.encode()).decode()

                self.db.execute_query(
                    """INSERT INTO messages (username, message, message_type, media_filename)
                       VALUES (%s, %s, %s, %s)""",
                    (username, db_encrypted, message_type, media_filename)
                )

                # Store in memory cache with master key encryption for re-encryption capability
                message = {
                    "id": message_id,
                    "username": username,
                    "message": db_encrypted,  # Store with master key encryption for re-encryption
                    "message_type": message_type,
                    "media_filename": media_filename,
                    "timestamp": datetime.utcnow().isoformat() + "Z",
                    "deleted": False
                }

                self.recent_messages.append(message)

                # Keep only recent messages in memory
                if len(self.recent_messages) > 100:
                    self.recent_messages.pop(0)

                logger.info(f"Message {message_id} added from {username}")
                return message_id

            except Exception as e:
                logger.error(f"Failed to add message: {e}")
                raise

    def get_recent_messages(self, limit: int = 50, user_fernet_key: str = None) -> List[Dict[str, Any]]:
        """Get recent messages for new connections, re-encrypted for specific user"""
        with self._lock:
            # If cache is empty, load from database
            if not self.recent_messages:
                self._load_recent_from_database(limit)

            recent = self.recent_messages[-limit:]

            # If no user key provided, return as-is (for backward compatibility)
            if not user_fernet_key:
                return recent

            # Re-encrypt messages for the specific user
            try:
                from cryptography.fernet import Fernet
                user_fernet = Fernet(user_fernet_key.encode())
                re_encrypted_messages = []

                logger.info(f"Re-encrypting {len(recent)} messages for user")

                for i, msg in enumerate(recent):
                    if msg.get("deleted", False):
                        continue

                    # Decrypt from master key and re-encrypt for user
                    try:
                        # Check if message has expected format
                        if "message" not in msg:
                            logger.warning(f"Message {i+1} missing 'message' field: {msg}")
                            continue

                        # Decrypt from database storage (master key)
                        db_encrypted = msg["message"]
                        if not db_encrypted:
                            logger.warning(f"Message {i+1} has empty content")
                            continue

                        logger.debug(f"Re-encrypting message {i+1}: {db_encrypted[:50]}...")

                        # Decrypt from master key
                        try:
                            decrypted_content = self.master_fernet.decrypt(db_encrypted.encode()).decode()
                            logger.debug(f"Decrypted content {i+1}: {decrypted_content[:50]}...")
                        except Exception as decrypt_error:
                            logger.error(f"Failed to decrypt with master key for message {i+1}: {decrypt_error}")
                            logger.error(f"Message content: {db_encrypted[:100]}...")
                            # Skip this message rather than crash
                            continue

                        # Re-encrypt for this specific user
                        user_encrypted = user_fernet.encrypt(decrypted_content.encode()).decode()
                        logger.debug(f"Re-encrypted for user {i+1}: {user_encrypted[:50]}...")

                        # Create new message dict with user encryption
                        user_msg = msg.copy()
                        user_msg["message"] = user_encrypted
                        re_encrypted_messages.append(user_msg)

                    except Exception as e:
                        logger.warning(f"Failed to re-encrypt message {msg.get('id', 'unknown')}: {e}")
                        logger.warning(f"Original message: {msg.get('message', 'NO_MESSAGE')[:100]}...")
                        continue

                logger.info(f"Successfully re-encrypted {len(re_encrypted_messages)} messages")
                return re_encrypted_messages

            except Exception as e:
                logger.error(f"Failed to re-encrypt messages for user: {e}")
                return []

    def delete_message(self, message_id: int) -> bool:
        """Mark a message as deleted"""
        with self._lock:
            try:
                # Update database
                rowcount = self.db.execute_query(
                    "UPDATE messages SET deleted = TRUE WHERE id = %s",
                    (message_id,)
                )

                # Update memory cache
                for msg in self.recent_messages:
                    if msg["id"] == message_id:
                        msg["deleted"] = True
                        break

                return rowcount > 0

            except Exception as e:
                logger.error(f"Failed to delete message {message_id}: {e}")
                return False

    def cleanup_old_messages(self):
        """Remove old messages from database"""
        try:
            cutoff = datetime.utcnow() - timedelta(hours=Config.MESSAGE_HISTORY_HOURS)

            rowcount = self.db.execute_query(
                "DELETE FROM messages WHERE timestamp < %s",
                (cutoff,)
            )

            if rowcount > 0:
                logger.info(f"Cleaned up {rowcount} old messages")

        except Exception as e:
            logger.error(f"Message cleanup error: {e}")

class SessionManager:
    """User session management"""

    def __init__(self):
        self.user_keys: Dict[str, str] = {}  # username -> fernet_key
        self.user_sids: Dict[str, str] = {}  # username -> socket_id
        self.active_connections: Dict[str, Dict[str, Any]] = {}  # sid -> session_info
        self._lock = threading.RLock()

    def create_session(self, username: str, sid: str, ip: str = None, user_agent: str = None) -> str:
        """Create a new user session"""
        with self._lock:
            # Clean up any existing session for this user
            old_sid = self.user_sids.get(username)
            if old_sid and old_sid in self.active_connections:
                logger.info(f"Cleaning up old session for {username} (SID: {old_sid[:8]}...)")
                del self.active_connections[old_sid]

            # Generate session key
            fernet_key = Fernet.generate_key().decode()

            # Store session info
            self.user_keys[username] = fernet_key
            self.user_sids[username] = sid
            self.active_connections[sid] = {
                "username": username,
                "ip": ip,
                "user_agent": user_agent,
                "connected_at": datetime.utcnow(),
                "last_seen": datetime.utcnow()
            }

            logger.info(f"Session created for {username} (SID: {sid[:8]}...)")
            return fernet_key

    def get_user_key(self, username: str) -> Optional[str]:
        """Get user's encryption key"""
        return self.user_keys.get(username)

    def get_user_sid(self, username: str) -> Optional[str]:
        """Get user's socket ID"""
        return self.user_sids.get(username)

    def update_last_seen(self, sid: str):
        """Update last seen timestamp for session"""
        if sid in self.active_connections:
            self.active_connections[sid]["last_seen"] = datetime.utcnow()

    def remove_session(self, sid: str) -> Optional[str]:
        """Remove a session"""
        with self._lock:
            if sid not in self.active_connections:
                return None

            session_info = self.active_connections.pop(sid)
            username = session_info["username"]

            # Clean up user mappings
            self.user_keys.pop(username, None)
            self.user_sids.pop(username, None)

            logger.info(f"Session removed for {username} (SID: {sid[:8]}...)")
            return username

    def cleanup_inactive_sessions(self):
        """Remove inactive sessions"""
        cutoff = datetime.utcnow() - timedelta(seconds=Config.SESSION_TIMEOUT)

        with self._lock:
            to_remove = []

            for sid, info in self.active_connections.items():
                if info["last_seen"] < cutoff:
                    to_remove.append(sid)

            for sid in to_remove:
                username = self.remove_session(sid)
                if username:
                    logger.info(f"Removed inactive session for {username}")

class ChatServer:
    """Main chat server application"""

    def __init__(self):
        # Validate configuration
        if not Config.validate_config():
            raise SystemExit(1)

        # Initialize components
        self.db = DatabaseManager()
        self.security = SecurityManager()
        self.messages = MessageManager(self.db)
        self.sessions = SessionManager()

        # Chat state
        self.chat_locked = False

        # Create Flask app
        self.app = Flask(__name__)
        self.app.config["SECRET_KEY"] = Config.SECRET_KEY
        self.app.config["MAX_CONTENT_LENGTH"] = Config.MAX_FILE_SIZE

        # Create SocketIO
        self.socketio = SocketIO(
            self.app,
            cors_allowed_origins=Config.CORS_ORIGINS,
            async_mode="threading"
        )

        # Register routes and handlers
        self._register_routes()
        self._register_socket_handlers()

        # Start background tasks
        self._start_background_tasks()

        logger.info("ChatBox server initialized successfully")

    def _register_routes(self):
        """Register HTTP routes"""

        @self.app.route("/", methods=["GET"])
        def index():
            return jsonify({
                "name": "ChatBox Server",
                "version": "2.0.0",
                "status": "running"
            })

        @self.app.route("/config", methods=["GET"])
        def get_config():
            return jsonify(Config.get_client_config())

        @self.app.route("/login", methods=["POST"])
        def login():
            return self._handle_login()

        @self.app.route("/register", methods=["POST"])
        def register():
            return self._handle_register()

        @self.app.route("/upload", methods=["POST"])
        def upload():
            return self._handle_upload()

        @self.app.route("/media/<filename>", methods=["GET"])
        def serve_media(filename):
            return self._serve_media(filename)

    def _register_socket_handlers(self):
        """Register Socket.IO event handlers"""

        @self.socketio.on("auth")
        def handle_auth(data):
            return self._handle_socket_auth(data)

        @self.socketio.on("send_message")
        def handle_send_message(data):
            return self._handle_send_message(data)

        @self.socketio.on("delete_message")
        def handle_delete_message(data):
            return self._handle_delete_message(data)

        @self.socketio.on("disconnect")
        def handle_disconnect():
            return self._handle_disconnect()

        @self.socketio.on("typing")
        def handle_typing(data):
            return self._handle_typing(data)

    def _handle_login(self):
        """Handle user login"""
        try:
            logger.info(f"Login attempt started")

            # Rate limiting
            client_ip = request.remote_addr or "unknown"
            logger.info(f"Client IP: {client_ip}")

            if not self.security.check_rate_limit(client_ip):
                return jsonify({"success": False, "error": "Rate limit exceeded"}), 429

            data = request.get_json(silent=True) or {}
            username = data.get("username", "").strip()
            password = data.get("password", "")

            logger.info(f"Login attempt for username: {username}")

            # Validate input
            if not username or not password:
                return jsonify({"success": False, "error": "Username and password required"}), 400

            if not self.security.validate_username(username):
                return jsonify({"success": False, "error": "Invalid username format"}), 400

            # Check user in database
            logger.info(f"Querying database for user: {username}")
            users = self.db.execute_query(
                "SELECT username, password, is_admin, is_muted FROM users WHERE username = %s",
                (username,),
                fetch=True
            )

            logger.info(f"Database query returned {len(users) if users else 0} users")

            if not users:
                logger.warning(f"No user found with username: {username}")
                return jsonify({"success": False, "error": "Invalid credentials"}), 401

            user_data = users[0]  # First row (dictionary)
            logger.info(f"User data fields: {list(user_data.keys()) if user_data else 'None'}")

            if not self.security.verify_password(password, user_data["password"]):
                logger.warning(f"Password verification failed for user: {username}")
                return jsonify({"success": False, "error": "Invalid credentials"}), 401

            logger.info(f"Password verification successful for user: {username}")

            # Update last login
            self.db.execute_query(
                "UPDATE users SET last_login = NOW(), login_attempts = 0 WHERE username = %s",
                (username,)
            )

            # Create session
            session_key = self.sessions.create_session(
                username,
                f"http_{uuid.uuid4().hex[:8]}",  # Temporary SID for HTTP
                client_ip,
                request.headers.get('User-Agent')
            )

            logger.info(f"User '{username}' logged in successfully")

            return jsonify({
                "success": True,
                "username": username,
                "fernet_key": session_key,
                "is_admin": bool(user_data.get("is_admin", False)),
                "is_muted": bool(user_data.get("is_muted", False))
            })

        except Exception as e:
            import traceback
            logger.error(f"Login error: {e}")
            logger.error(f"Login error traceback: {traceback.format_exc()}")
            return jsonify({"success": False, "error": "Internal server error"}), 500

    def _handle_register(self):
        """Handle user registration"""
        try:
            # Check if registration is enabled
            if not Config.REGISTRATION_ENABLED:
                return jsonify({"success": False, "error": "Registration is currently disabled"}), 403

            # Rate limiting
            client_ip = request.remote_addr
            if not self.security.check_rate_limit(client_ip):
                return jsonify({"success": False, "error": "Rate limit exceeded"}), 429

            data = request.get_json(silent=True) or {}
            username = data.get("username", "").strip()
            password = data.get("password", "")

            # Validate input
            if not self.security.validate_username(username):
                return jsonify({"success": False, "error": "Invalid username format"}), 400

            valid_password, password_error = self.security.validate_password(password)
            if not valid_password:
                return jsonify({"success": False, "error": password_error}), 400

            # Check if user exists
            existing = self.db.execute_query(
                "SELECT username FROM users WHERE username = %s",
                (username,),
                fetch=True
            )

            if existing:
                return jsonify({"success": False, "error": "Username already exists"}), 409

            # Create user
            hashed_password = self.security.hash_password(password)

            self.db.execute_query(
                "INSERT INTO users (username, password) VALUES (%s, %s)",
                (username, hashed_password)
            )

            logger.info(f"User '{username}' registered successfully")

            return jsonify({
                "success": True,
                "message": "Registration successful"
            }), 201

        except Exception as e:
            logger.error(f"Registration error: {e}")
            return jsonify({"success": False, "error": "Internal server error"}), 500

    def _handle_upload(self):
        """Handle file upload"""
        try:
            if 'file' not in request.files:
                return jsonify({"success": False, "error": "No file provided"}), 400

            file = request.files['file']
            if file.filename == '':
                return jsonify({"success": False, "error": "No file selected"}), 400

            # Validate file type
            file_type = self.security.validate_file_type(file.filename, file.content_type)
            if not file_type:
                return jsonify({"success": False, "error": "Unsupported file type"}), 400

            # Generate secure filename
            secure_filename = self.security.generate_secure_filename(file.filename)
            file_path = Config.UPLOAD_DIR / secure_filename

            # Read file data and encrypt it
            file.seek(0)
            file_data = file.read()
            file_size = len(file_data)

            # Encrypt file data with master key
            encrypted_data = self.messages.master_fernet.encrypt(file_data)

            # Save encrypted file
            with open(str(file_path), 'wb') as encrypted_file:
                encrypted_file.write(encrypted_data)

            # Set permissions
            try:
                os.chmod(str(file_path), 0o644)
            except:
                pass

            logger.info(f"File uploaded successfully: {secure_filename} ({file_size} bytes)")

            return jsonify({
                "success": True,
                "filename": secure_filename,
                "url": f"/media/{secure_filename}",
                "type": file_type,
                "size": file_size
            })

        except Exception as e:
            logger.error(f"Upload error: {e}")
            return jsonify({"success": False, "error": "Upload failed"}), 500

    def _serve_media(self, filename: str):
        """Serve uploaded media files with decryption"""
        try:
            # Security: validate filename
            secure_filename = os.path.basename(filename)
            if '..' in secure_filename or '/' in secure_filename:
                return jsonify({"error": "Invalid filename"}), 400

            file_path = Config.UPLOAD_DIR / secure_filename

            if not file_path.exists():
                return jsonify({"error": "File not found"}), 404

            # Read and decrypt the file
            with open(str(file_path), 'rb') as encrypted_file:
                encrypted_data = encrypted_file.read()

            # Decrypt file data with master key
            try:
                decrypted_data = self.messages.master_fernet.decrypt(encrypted_data)
            except Exception as e:
                logger.error(f"File decryption error for {filename}: {e}")
                return jsonify({"error": "File decryption failed"}), 500

            # Determine content type
            import mimetypes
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

            # Create response with decrypted data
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
            logger.error(f"Media serve error: {e}")
            return jsonify({"error": "Could not serve file"}), 500

    def _handle_socket_auth(self, data):
        """Handle socket authentication"""
        try:
            username = data.get("username")
            fernet_key = data.get("fernet_key")

            if not username or not fernet_key:
                disconnect()
                return

            # Verify session
            stored_key = self.sessions.get_user_key(username)
            if stored_key != fernet_key:
                logger.warning(f"Invalid session key for {username}")
                disconnect()
                return

            # Update session with real socket ID
            sid = request.sid
            self.sessions.user_sids[username] = sid
            self.sessions.active_connections[sid] = {
                "username": username,
                "fernet_key": fernet_key,
                "connected_at": datetime.utcnow(),
                "last_seen": datetime.utcnow()
            }

            # Send system message first
            emit("system", {"message": f"Welcome to ChatBox, {username}!"})

            # Chat history removed - starting fresh session without old encrypted messages

            # Send current online users to the new user first
            online_users = self._get_online_users()
            for online_user in online_users:
                if online_user != username:  # Don't send their own status yet
                    self.socketio.emit("user_status", {
                        "username": online_user,
                        "online": True,
                        "timestamp": datetime.utcnow().isoformat() + "Z"
                    }, room=sid)

            # Then broadcast this user's online status to all users (including themselves)
            # This ensures all users see each other as online
            self._broadcast_user_status(username, True)

            # Send a delayed status update to ensure the new user sees themselves as online
            # This addresses race conditions where broadcast might happen before client is ready
            def delayed_status_update():
                time.sleep(0.1)  # Small delay to ensure client is ready
                self.socketio.emit("user_status", {
                    "username": username,
                    "online": True,
                    "timestamp": datetime.utcnow().isoformat() + "Z"
                }, room=sid)

            self.socketio.start_background_task(delayed_status_update)

            logger.info(f"Socket authenticated for {username}")

        except Exception as e:
            logger.error(f"Socket auth error: {e}")
            disconnect()

    def _handle_send_message(self, data):
        """Handle message sending"""
        try:
            sid = request.sid
            if sid not in self.sessions.active_connections:
                return

            username = self.sessions.active_connections[sid]["username"]
            self.sessions.update_last_seen(sid)

            message_content = data.get("message", "")
            message_type = data.get("type", "text")
            media_filename = data.get("media_filename")
            temp_id = data.get("temp_id")
            client_timestamp = data.get("client_timestamp")

            if not message_content:
                return

            # Check user permissions
            user_rows = self.db.execute_query(
                "SELECT is_admin, is_muted FROM users WHERE username = %s",
                (username,),
                fetch=True
            )
            if not user_rows:
                return

            user_data = user_rows[0]  # Get first (and only) row (dictionary)
            is_admin = bool(user_data.get("is_admin", False))
            is_muted = bool(user_data.get("is_muted", False))

            # Check if user is muted
            if is_muted:
                self._send_admin_response(username, "🔇 You are muted and cannot send messages.")
                return

            # Check if chat is locked and user is not admin
            if self.chat_locked and not is_admin:
                self._send_admin_response(username, "🔒 Chat is locked. Only admins can send messages.")
                return

            # Decrypt message to check for admin commands
            if is_admin and message_type == "text":
                try:
                    # Get user's fernet key for decryption
                    fernet_key = self.sessions.active_connections.get(sid, {}).get("fernet_key")
                    if fernet_key:
                        from cryptography.fernet import Fernet
                        user_fernet = Fernet(fernet_key.encode())
                        decrypted_message = user_fernet.decrypt(message_content.encode()).decode()

                        # Handle admin commands
                        if decrypted_message.startswith('/'):
                            self._handle_admin_command(username, decrypted_message, temp_id)
                            return  # Don't process as regular message
                except Exception as e:
                    logger.warning(f"Failed to decrypt message for command check: {e}")

            # Add message to storage
            message_id = self.messages.add_message(
                username=username,
                encrypted_content=message_content,
                message_type=message_type,
                media_filename=media_filename
            )

            # Broadcast to each user with their own encryption
            self._broadcast_message_to_users(
                message_id=message_id,
                username=username,
                message_content=message_content,
                message_type=message_type,
                media_filename=media_filename,
                timestamp=client_timestamp or (datetime.utcnow().isoformat() + "Z")
            )

            # Confirm message to sender
            if temp_id:
                emit("message_confirmed", {"temp_id": temp_id, "real_id": message_id})

            logger.info(f"Message {message_id} sent by {username}")

        except Exception as e:
            logger.error(f"Send message error: {e}")

    def _handle_admin_command(self, admin_username: str, command: str, temp_id: Optional[str] = None):
        """Handle admin commands"""
        try:
            parts = command.split(maxsplit=2)
            cmd = parts[0].lower()

            if cmd == "/mute" and len(parts) >= 2:
                target_username = parts[1]

                #if target_username == admin_username:
                    #self._send_admin_response(admin_username, f"❌ You cannot mute yourself!", temp_id)
                    #return False

                success = self._mute_user(target_username)
                if success:
                    self._send_system_message(f"🔇 {target_username} has been muted by {admin_username}")
                else:
                    self._send_admin_response(admin_username, f"❌ Failed to mute {target_username}", temp_id)

            elif cmd == "/unmute" and len(parts) >= 2:
                target_username = parts[1]
                success = self._unmute_user(target_username)
                if success:
                    self._send_system_message(f"🔊 {target_username} has been unmuted by {admin_username}")
                else:
                    self._send_admin_response(admin_username, f"❌ Failed to unmute {target_username}", temp_id)

            elif cmd == "/announce" and len(parts) >= 2:
                announcement = " ".join(parts[1:])
                self._send_announcement(admin_username, announcement)

            elif cmd == "/lock":
                self._set_chat_lock(True)
                self._send_system_message(f"🔒 Chat has been locked by {admin_username}. Only admins can now send messages.")

            elif cmd == "/unlock":
                self._set_chat_lock(False)
                self._send_system_message(f"🔓 Chat has been unlocked by {admin_username}. All users can now send messages.")

            else:
                self._send_admin_response(admin_username, f"❌ Unknown command: {cmd}", temp_id)

        except Exception as e:
            logger.error(f"Admin command error: {e}")
            self._send_admin_response(admin_username, f"❌ Command error: {str(e)}", temp_id)

    def _mute_user(self, username: str) -> bool:
        """Mute a user"""
        try:
            # Check user permissions
            user_rows = self.db.execute_query(
                "SELECT is_admin, is_muted FROM users WHERE username = %s",
                (username,),
                fetch=True
            )
            if not user_rows:
                logger.error(f"User {username} not found")
                return False

            user_data = user_rows[0]  # Get first (and only) row (dictionary)
            is_admin = bool(user_data.get("is_admin", False))
            if is_admin:
                logger.error(f"User is an admin: {username}")
                return False

        except Exception as e:
            logger.error(f"Mute user admin check error: {e}")
            return False

        try:
            result = self.db.execute_query(
                "UPDATE users SET is_muted = TRUE WHERE username = %s",
                (username,)
            )
            return result is not None
        except Exception as e:
            logger.error(f"Error muting user {username}: {e}")
            return False

    def _unmute_user(self, username: str) -> bool:
        """Unmute a user"""
        try:
            result = self.db.execute_query(
                "UPDATE users SET is_muted = FALSE WHERE username = %s",
                (username,)
            )
            return result is not None
        except Exception as e:
            logger.error(f"Error unmuting user {username}: {e}")
            return False

    def _set_chat_lock(self, locked: bool):
        """Set chat lock state"""
        # Store in memory for now - could be stored in database for persistence
        self.chat_locked = locked

    def _send_announcement(self, admin_username: str, message: str):
        """Send announcement to all users"""
        try:
            # Get admin's client timestamp if available
            admin_sid = self.sessions.user_sids.get(admin_username)
            current_time = datetime.utcnow().isoformat() + "Z"  # Mark as UTC with Z suffix

            # Encrypt announcement for each connected user
            announcement_data = {
                "id": str(uuid.uuid4()),
                "username": admin_username,
                "type": "announcement",
                "timestamp": current_time,
                "can_delete": False
            }

            # Send to all connected users with their own encryption
            for sid, conn_data in self.sessions.active_connections.items():
                try:
                    fernet_key = conn_data.get("fernet_key")
                    if fernet_key:
                        from cryptography.fernet import Fernet
                        user_fernet = Fernet(fernet_key.encode())
                        encrypted_msg = user_fernet.encrypt(message.encode()).decode()

                        announcement_data["message"] = encrypted_msg
                        self.socketio.emit("receive_message", announcement_data, room=sid)
                except Exception as e:
                    logger.error(f"Failed to send announcement to {sid}: {e}")

        except Exception as e:
            logger.error(f"Announcement error: {e}")

    def _send_system_message(self, message: str):
        """Send system message to all users"""
        self.socketio.emit("system", {"message": message})

    def _broadcast_user_status(self, username: str, online: bool):
        """Broadcast user online/offline status to all users"""
        try:
            status_data = {
                "username": username,
                "online": online,
                "timestamp": datetime.utcnow().isoformat() + "Z"
            }
            self.socketio.emit("user_status", status_data)
            logger.debug(f"Broadcasted {username} status: {'online' if online else 'offline'}")
        except Exception as e:
            logger.error(f"Failed to broadcast user status: {e}")

    def _get_online_users(self) -> List[str]:
        """Get list of currently online users"""
        return [conn_data.get("username") for conn_data in self.sessions.active_connections.values()
                if conn_data.get("username")]

    def _broadcast_message_to_users(self, message_id: int, username: str, message_content: str,
                                   message_type: str, media_filename: str = None, timestamp: str = None):
        """Broadcast message to all connected users with individual encryption"""
        try:
            # First, decrypt the original message (it comes encrypted with sender's key)
            sender_sid = self.sessions.user_sids.get(username)
            if not sender_sid or sender_sid not in self.sessions.active_connections:
                logger.error(f"Could not find sender {username} for message broadcast")
                return

            sender_fernet_key = self.sessions.active_connections[sender_sid]["fernet_key"]
            if not sender_fernet_key:
                logger.error(f"No encryption key for sender {username}")
                return

            # Decrypt the message content
            from cryptography.fernet import Fernet
            sender_fernet = Fernet(sender_fernet_key.encode())
            decrypted_message = sender_fernet.decrypt(message_content.encode()).decode()

            # Send to each connected user with their own encryption
            for sid, conn_data in self.sessions.active_connections.items():
                try:
                    user_fernet_key = conn_data.get("fernet_key")
                    if user_fernet_key:
                        user_fernet = Fernet(user_fernet_key.encode())
                        user_encrypted_msg = user_fernet.encrypt(decrypted_message.encode()).decode()

                        broadcast_data = {
                            "id": message_id,
                            "username": username,
                            "message": user_encrypted_msg,
                            "type": message_type,
                            "media_filename": media_filename,
                            "timestamp": timestamp,
                            "can_delete": True
                        }

                        self.socketio.emit("receive_message", broadcast_data, room=sid)
                except Exception as e:
                    logger.error(f"Failed to send message to {sid}: {e}")

        except Exception as e:
            logger.error(f"Broadcast message error: {e}")

    def _send_admin_response(self, admin_username: str, message: str, temp_id: Optional[str] = None):
        """Send response back to admin user"""
        try:
            admin_sid = self.sessions.user_sids.get(admin_username)
            if admin_sid:
                self.socketio.emit("system", {"message": message}, room=admin_sid)
                if temp_id:
                    self.socketio.emit("message_confirmed", {"temp_id": temp_id, "real_id": "system"}, room=admin_sid)
        except Exception as e:
            logger.error(f"Error sending admin response: {e}")

    def _handle_delete_message(self, data):
        """Handle message deletion"""
        try:
            sid = request.sid
            if sid not in self.sessions.active_connections:
                return

            username = self.sessions.active_connections[sid]["username"]
            message_id = data.get("message_id")

            if not message_id:
                return

            # Check if user can delete this message (admin or message owner)
            # For now, allow deletion by anyone (can be restricted later)
            if self.messages.delete_message(message_id):
                # Broadcast deletion to all users
                self.socketio.emit("message_deleted", {"message_id": message_id})
                logger.info(f"Message {message_id} deleted by {username}")

        except Exception as e:
            logger.error(f"Delete message error: {e}")

    def _handle_disconnect(self):
        """Handle socket disconnection"""
        try:
            sid = request.sid
            username = self.sessions.remove_session(sid)

            if username:
                logger.info(f"User {username} disconnected")
                # Broadcast user offline status to all users
                self._broadcast_user_status(username, False)

        except Exception as e:
            logger.error(f"Disconnect error: {e}")

    def _handle_typing(self, data):
        """Handle typing indicator"""
        try:
            sid = request.sid
            if sid not in self.sessions.active_connections:
                return

            username = self.sessions.active_connections[sid]["username"]
            is_typing = data.get("typing", False)

            # Broadcast typing status to all other users
            typing_data = {
                "username": username,
                "typing": is_typing,
                "timestamp": datetime.utcnow().isoformat() + "Z"
            }

            # Send to all users except the sender
            for other_sid, conn_data in self.sessions.active_connections.items():
                if other_sid != sid:
                    self.socketio.emit("typing_status", typing_data, room=other_sid)

            logger.debug(f"{username} typing: {is_typing}")

        except Exception as e:
            logger.error(f"Typing indicator error: {e}")

    def _start_background_tasks(self):
        """Start background maintenance tasks"""

        def cleanup_task():
            """Periodic cleanup task"""
            while True:
                try:
                    time.sleep(Config.CLEANUP_INTERVAL)

                    # Clean up inactive sessions
                    self.sessions.cleanup_inactive_sessions()

                    # Clean up old messages
                    self.messages.cleanup_old_messages()

                except Exception as e:
                    logger.error(f"Cleanup task error: {e}")

        # Start cleanup thread
        cleanup_thread = threading.Thread(target=cleanup_task, daemon=True)
        cleanup_thread.start()

        logger.info("Background tasks started")

    def run(self, host: str = None, port: int = None, debug: bool = None):
        """Run the server"""
        host = host or Config.SERVER_HOST
        port = port or Config.SERVER_PORT
        debug = debug if debug is not None else Config.DEBUG

        logger.info(f"Starting ChatBox server on {host}:{port}")

        try:
            self.socketio.run(
                self.app,
                host=host,
                port=port,
                debug=debug,
                use_reloader=False,  # Disable reloader to prevent double startup
                allow_unsafe_werkzeug=True  # Allow development server (not for production)
            )
        except KeyboardInterrupt:
            logger.info("Server shutdown requested")
        finally:
            self.cleanup()

    def cleanup(self):
        """Cleanup server resources"""
        try:
            logger.info("Cleaning up server resources...")
            self.db.close()
        except Exception as e:
            logger.error(f"Cleanup error: {e}")

def create_user(username: str, password: str, is_admin: bool = False):
    """Create a new user (CLI utility)"""
    try:
        db = DatabaseManager()
        security = SecurityManager()

        # Validate input
        if not security.validate_username(username):
            print(f"Error: Invalid username format")
            return False

        valid_password, password_error = security.validate_password(password)
        if not valid_password:
            print(f"Error: {password_error}")
            return False

        # Check if user exists
        existing = db.execute_query(
            "SELECT username FROM users WHERE username = %s",
            (username,),
            fetch=True
        )

        if existing:
            print(f"Error: Username '{username}' already exists")
            return False

        # Create user
        hashed_password = security.hash_password(password)

        db.execute_query(
            "INSERT INTO users (username, password, is_admin) VALUES (%s, %s, %s)",
            (username, hashed_password, is_admin)
        )

        user_type = "admin" if is_admin else "user"
        print(f"Success: {user_type.capitalize()} '{username}' created successfully")
        return True

    except Exception as e:
        print(f"Error creating user: {e}")
        return False
    finally:
        if 'db' in locals():
            db.close()

def list_users():
    """List all users (CLI utility)"""
    try:
        db = DatabaseManager()

        users = db.execute_query(
            "SELECT username, is_admin, is_muted, created_at, last_login FROM users ORDER BY created_at",
            fetch=True
        )

        if not users:
            print("No users found")
            return

        print(f"{'Username':<20} {'Type':<10} {'Status':<10} {'Created':<20} {'Last Login':<20}")
        print("-" * 90)

        for user in users:
            user_type = "Admin" if user['is_admin'] else "User"
            status = "Muted" if user['is_muted'] else "Active"
            created = user['created_at'].strftime("%Y-%m-%d %H:%M") if user['created_at'] else "N/A"
            last_login = user['last_login'].strftime("%Y-%m-%d %H:%M") if user['last_login'] else "Never"

            print(f"{user['username']:<20} {user_type:<10} {status:<10} {created:<20} {last_login:<20}")

    except Exception as e:
        print(f"Error listing users: {e}")
    finally:
        if 'db' in locals():
            db.close()

def delete_user(username: str):
    """Delete a user (CLI utility)"""
    try:
        db = DatabaseManager()

        rowcount = db.execute_query(
            "DELETE FROM users WHERE username = %s",
            (username,)
        )

        if rowcount > 0:
            print(f"Success: User '{username}' deleted")
            return True
        else:
            print(f"Error: User '{username}' not found")
            return False

    except Exception as e:
        print(f"Error deleting user: {e}")
        return False
    finally:
        if 'db' in locals():
            db.close()

def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(description="ChatBox Secure Chat Server")

    # Server commands
    parser.add_argument("--run", action="store_true", help="Run the server")

    # User management commands
    parser.add_argument("--create-user", action="store_true", help="Create a new user")
    parser.add_argument("--create-admin", action="store_true", help="Create a new admin user")
    parser.add_argument("--list-users", action="store_true", help="List all users")
    parser.add_argument("--delete-user", type=str, help="Delete a user by username")

    # User management parameters
    parser.add_argument("--username", type=str, help="Username for user operations")
    parser.add_argument("--password", type=str, help="Password for user operations")

    args = parser.parse_args()

    # User management commands
    if args.create_user or args.create_admin:
        if not args.username or not args.password:
            print("Error: --username and --password required")
            return

        create_user(args.username, args.password, args.create_admin)
        return

    if args.list_users:
        list_users()
        return

    if args.delete_user:
        delete_user(args.delete_user)
        return

    # Default: run server
    try:
        server = ChatServer()
        server.run()
    except Exception as e:
        logger.error(f"Server startup failed: {e}")
        raise SystemExit(1)

if __name__ == "__main__":
    main()