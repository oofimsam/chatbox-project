#!/usr/bin/env python3
"""
Test script to verify .env configuration is working properly
"""

import sys
import os

def test_env_config():
    print("Testing .env configuration...")
    print("=" * 50)

    try:
        # Test config loading
        from config import Config
        print("[OK] Configuration module loaded successfully")

        # Test database config
        print(f"[INFO] Database Host: {Config.DB_CONFIG['host']}")
        print(f"[INFO] Database Name: {Config.DB_CONFIG['database']}")

        # Test server config
        print(f"[INFO] Server: {Config.SERVER_HOST}:{Config.SERVER_PORT}")
        print(f"[INFO] Debug Mode: {Config.DEBUG}")

        # Test security settings
        print(f"[INFO] Min Password Length: {Config.MIN_PASSWORD_LEN}")
        print(f"[INFO] Rate Limiting Enabled: {Config.RATE_LIMIT_ENABLED}")

        # Test file settings
        print(f"[INFO] Upload Directory: {Config.UPLOAD_DIR}")
        print(f"[INFO] Max File Size: {Config.MAX_FILE_SIZE} bytes")

        # Test logging settings
        print(f"[INFO] Log Level: {Config.LOG_LEVEL}")

        print("\n[SUCCESS] All configuration values loaded from .env file!")

    except ImportError as e:
        print(f"[ERROR] Import failed: {e}")
        return False
    except Exception as e:
        print(f"[ERROR] Configuration error: {e}")
        return False

    return True

def test_client_config():
    print("\nTesting client configuration...")
    print("=" * 50)

    try:
        from main_modern import Config as ClientConfig
        print("[OK] Client configuration loaded successfully")

        print(f"[INFO] HTTP Server URL: {ClientConfig.HTTP_SERVER_URL}")
        print(f"[INFO] WebSocket URL: {ClientConfig.WS_SERVER_URL}")
        print(f"[INFO] Upload Endpoint: {ClientConfig.UPLOAD_ENDPOINT}")
        print(f"[INFO] Media Base URL: {ClientConfig.MEDIA_BASE}")
        print(f"[INFO] Audio Sample Rate: {ClientConfig.AUDIO_SAMPLE_RATE}")

        print("\n[SUCCESS] Client configuration working properly!")

    except ImportError as e:
        print(f"[ERROR] Client import failed: {e}")
        return False
    except Exception as e:
        print(f"[ERROR] Client configuration error: {e}")
        return False

    return True

def show_env_file():
    print("\nCurrent .env file contents:")
    print("=" * 50)

    try:
        with open('.env', 'r') as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if line and not line.startswith('#'):
                    # Hide sensitive values
                    if 'PASSWORD' in line or 'SECRET' in line or 'KEY' in line:
                        key, _ = line.split('=', 1)
                        print(f"{line_num:2}: {key}=***HIDDEN***")
                    else:
                        print(f"{line_num:2}: {line}")
                elif line.startswith('#'):
                    print(f"{line_num:2}: {line}")

    except FileNotFoundError:
        print("[ERROR] .env file not found!")
        return False
    except Exception as e:
        print(f"[ERROR] Error reading .env file: {e}")
        return False

    return True

if __name__ == "__main__":
    print("ChatBox .env Configuration Test")
    print("=" * 50)

    success = True

    # Test server config
    if not test_env_config():
        success = False

    # Test client config
    if not test_client_config():
        success = False

    # Show env file
    if not show_env_file():
        success = False

    print("\n" + "=" * 50)
    if success:
        print("[OVERALL] All tests passed! .env configuration is working correctly.")
        print("\nNext steps:")
        print("1. Update database credentials in .env file")
        print("2. Set a secure FLASK_SECRET_KEY for production")
        print("3. Run: python server_modern.py")
        print("4. Run: python main_modern.py")
    else:
        print("[OVERALL] Some tests failed. Please check the errors above.")
        print("\nTroubleshooting:")
        print("1. Make sure python-dotenv is installed: pip install python-dotenv")
        print("2. Verify .env file exists and has proper format")
        print("3. Check file permissions")

    sys.exit(0 if success else 1)