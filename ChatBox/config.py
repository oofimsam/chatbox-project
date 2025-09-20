"""
ChatBox Configuration Management
=============================
Centralized configuration with environment variable support
"""

import os
from typing import Dict, Set
from pathlib import Path
import logging

# Load environment variables from .env file
from dotenv import load_dotenv, dotenv_values

# Load .env file
load_dotenv()

# Get configuration values from .env file with fallbacks
def get_env(key: str, default: str = None, convert_type: type = str):
    """Get environment variable with type conversion"""
    value = os.getenv(key, default)
    if value is None:
        return None

    if convert_type == bool:
        return value.lower() in ('true', '1', 'yes', 'on')
    elif convert_type == int:
        try:
            return int(value)
        except (ValueError, TypeError):
            return int(default) if default else 0
    elif convert_type == list:
        return value.split(',') if value else []
    else:
        return value

logger = logging.getLogger(__name__)

class Config:
    """Centralized configuration management using .env file"""

    # Server Configuration
    SERVER_HOST = get_env("CHAT_SERVER_HOST", "127.0.0.1")
    SERVER_PORT = get_env("CHAT_SERVER_PORT", "5000", int)
    DEBUG = get_env("FLASK_DEBUG", "false", bool)

    # Database Configuration
    DB_CONFIG = {
        "host": get_env("DB_HOST", "localhost"),
        "user": get_env("DB_USER", "root"),
        "password": get_env("DB_PASSWORD", "password"),
        "database": get_env("DB_NAME", "chatdb"),
        "autocommit": False,
        "charset": "utf8mb4",
        "use_unicode": True,
    }

    # Security Configuration
    SECRET_KEY = get_env("FLASK_SECRET_KEY")
    if not SECRET_KEY or SECRET_KEY == "your-very-secure-secret-key-change-this-in-production":
        logger.warning("FLASK_SECRET_KEY not properly set, using default (INSECURE)")
        SECRET_KEY = "dev-secret-key-change-in-production"

    # File Upload Configuration
    UPLOAD_DIR = Path(get_env("UPLOAD_DIR", "./uploads")).resolve()
    MAX_FILE_SIZE = get_env("MAX_FILE_SIZE", "10485760", int)  # 10MB

    # User Limits
    MAX_USERNAME_LEN = get_env("MAX_USERNAME_LEN", "50", int)
    MIN_PASSWORD_LEN = get_env("MIN_PASSWORD_LEN", "8", int)
    MAX_MESSAGE_LEN = get_env("MAX_MESSAGE_LEN", "4000", int)
    MAX_MESSAGES_PER_HOUR = get_env("MAX_MESSAGES_PER_HOUR", "100", int)
    MAX_LOGIN_ATTEMPTS = get_env("MAX_LOGIN_ATTEMPTS", "5", int)

    # File Type Configuration
    ALLOWED_EXTENSIONS: Dict[str, Set[str]] = {
        'image': {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp'},
        'audio': {'.wav', '.mp3', '.ogg', '.m4a', '.flac'}
    }

    # CORS Configuration
    CORS_ORIGINS = get_env("CORS_ORIGINS", "http://localhost:*,https://localhost:*", list)

    # Session and Cleanup Configuration
    SESSION_TIMEOUT = get_env("SESSION_TIMEOUT", "300", int)  # 5 minutes
    MESSAGE_HISTORY_HOURS = get_env("MESSAGE_HISTORY_HOURS", "24", int)  # 24 hours
    CLEANUP_INTERVAL = get_env("CLEANUP_INTERVAL", "60", int)  # 1 minute

    # Rate Limiting Configuration
    RATE_LIMIT_ENABLED = get_env("RATE_LIMIT_ENABLED", "true", bool)
    RATE_LIMIT_REQUESTS = get_env("RATE_LIMIT_REQUESTS", "60", int)
    RATE_LIMIT_WINDOW = get_env("RATE_LIMIT_WINDOW", "60", int)  # seconds

    # Registration Configuration
    REGISTRATION_ENABLED = get_env("REGISTRATION_ENABLED", "true", bool)

    # Logging Configuration
    LOG_LEVEL = get_env("LOG_LEVEL", "INFO").upper()
    LOG_FORMAT = get_env("LOG_FORMAT", "%(asctime)s - %(name)s - %(levelname)s - %(message)s")

    @classmethod
    def validate_config(cls) -> bool:
        """Validate critical configuration settings"""
        errors = []

        # Validate database password in production
        if not cls.DEBUG and not cls.DB_CONFIG["password"]:
            errors.append("DB_PASSWORD must be set in production")

        # Validate secret key in production
        if not cls.DEBUG and cls.SECRET_KEY == "dev-secret-key-change-in-production":
            errors.append("FLASK_SECRET_KEY must be set in production")

        # Validate directories
        try:
            cls.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            errors.append(f"Cannot create upload directory: {e}")

        # Validate numeric limits
        if cls.MIN_PASSWORD_LEN < 8:
            errors.append("MIN_PASSWORD_LEN must be at least 8")

        if cls.MAX_USERNAME_LEN < 3:
            errors.append("MAX_USERNAME_LEN must be at least 3")

        if errors:
            logger.error("Configuration validation failed:")
            for error in errors:
                logger.error(f"  - {error}")
            return False

        logger.info("Configuration validation passed")
        return True

    @classmethod
    def setup_logging(cls):
        """Setup application logging"""
        logging.basicConfig(
            level=getattr(logging, cls.LOG_LEVEL),
            format=cls.LOG_FORMAT,
            handlers=[
                logging.StreamHandler(),
                logging.FileHandler('chatbox.log') if not cls.DEBUG else logging.NullHandler()
            ]
        )

    @classmethod
    def get_client_config(cls) -> Dict:
        """Get configuration safe for client consumption"""
        # Convert sets to lists for JSON serialization
        allowed_extensions = {
            key: list(value) for key, value in cls.ALLOWED_EXTENSIONS.items()
        }

        return {
            "max_file_size": cls.MAX_FILE_SIZE,
            "max_message_length": cls.MAX_MESSAGE_LEN,
            "allowed_extensions": allowed_extensions,
            "registration_enabled": cls.REGISTRATION_ENABLED,
            "server_version": "2.0.0"
        }