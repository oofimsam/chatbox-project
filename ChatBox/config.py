"""
Configuration management for ChatBox application
Provides secure configuration loading with environment variables
"""

import os
from typing import Dict, Any


class Config:
    """Secure configuration management"""
    
    # Server Configuration
    SERVER_HOST = os.getenv("CHAT_SERVER_HOST", "127.0.0.1")
    SERVER_PORT = int(os.getenv("CHAT_SERVER_PORT", "5000"))
    
    # Database Configuration
    DB_CONFIG = {
        "host": os.getenv("DB_HOST", "localhost"),
        "user": os.getenv("DB_USER", "chatapp"),
        "password": os.getenv("DB_PASSWORD", ""),
        "database": os.getenv("DB_NAME", "chatdb"),
        "autocommit": False,
    }
    
    # Client Configuration
    HTTP_SERVER_URL = os.getenv("CHAT_SERVER_URL", f"http://{SERVER_HOST}:{SERVER_PORT}")
    WS_SERVER_URL = os.getenv("CHAT_WS_URL", f"http://{SERVER_HOST}:{SERVER_PORT}")
    
    # Security Configuration
    FLASK_SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "")
    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:*,https://localhost:*").split(",")
    
    # File Upload Configuration
    UPLOAD_DIR = os.path.abspath(os.getenv("UPLOAD_DIR", "./uploads"))
    MAX_FILE_SIZE = int(os.getenv("MAX_FILE_SIZE", str(5 * 1024 * 1024)))  # 5MB default
    
    # Application Limits
    MAX_USERNAME_LEN = int(os.getenv("MAX_USERNAME_LEN", "30"))
    MIN_PASSWORD_LEN = int(os.getenv("MIN_PASSWORD_LEN", "8"))
    MAX_MESSAGE_LEN = int(os.getenv("MAX_MESSAGE_LEN", "2000"))
    MAX_MESSAGES_PER_HOUR = int(os.getenv("MAX_MESSAGES_PER_HOUR", "100"))
    MAX_LOGIN_ATTEMPTS = int(os.getenv("MAX_LOGIN_ATTEMPTS", "5"))
    
    # File Type Configuration
    ALLOWED_EXTENSIONS = {
        'image': {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp'},
        'audio': {'.wav', '.mp3', '.ogg', '.m4a'}
    }
    
    # UI Configuration
    COLORS = {
        'bg': '#2b2b2b',
        'fg': '#ffffff',
        'select_bg': '#404040',
        'select_fg': '#ffffff',
        'entry_bg': '#404040',
        'entry_fg': '#ffffff',
        'button_bg': '#505050',
        'button_fg': '#ffffff',
        'button_active': '#606060',
        'accent': '#0d7377',
        'accent_hover': '#14a085',
        'error': '#ff6b6b',
        'success': '#27ae60',
        'info': '#3498db',
        'you_color': '#00bcd4',
        'other_color': '#ff9800',
        'system_color': '#9e9e9e',
        'admin_color': '#FFD700'
    }
    
    @classmethod
    def validate_security_config(cls) -> bool:
        """Validate critical security configuration"""
        errors = []
        
        if not cls.DB_CONFIG["password"]:
            errors.append("DB_PASSWORD environment variable must be set")
            
        if not cls.FLASK_SECRET_KEY:
            errors.append("FLASK_SECRET_KEY environment variable must be set")
            
        if cls.MIN_PASSWORD_LEN < 8:
            errors.append("MIN_PASSWORD_LEN must be at least 8")
            
        if errors:
            print("[SECURITY ERROR] Configuration validation failed:")
            for error in errors:
                print(f"  - {error}")
            return False
            
        return True
    
    @classmethod
    def get_client_config(cls) -> Dict[str, Any]:
        """Get client-safe configuration"""
        return {
            "HTTP_SERVER_URL": cls.HTTP_SERVER_URL,
            "WS_SERVER_URL": cls.WS_SERVER_URL,
            "MAX_FILE_SIZE": cls.MAX_FILE_SIZE,
            "MAX_MESSAGE_LEN": cls.MAX_MESSAGE_LEN,
            "COLORS": cls.COLORS,
            "ALLOWED_EXTENSIONS": cls.ALLOWED_EXTENSIONS
        }