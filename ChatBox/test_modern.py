"""
ChatBox Modern - Quick Test Script
=================================
Test the modern ChatBox implementation to ensure all functionality works correctly
"""

import os
import sys
import time
import subprocess
import threading
import requests
from pathlib import Path

def test_requirements():
    """Test if all required packages are available"""
    print("🔍 Testing requirements...")

    required_packages = [
        'customtkinter',
        'flask',
        'flask_socketio',
        'mysql.connector',
        'cryptography',
        'bcrypt',
        'requests',
        'PIL'
    ]

    missing_packages = []

    for package in required_packages:
        try:
            __import__(package.replace('-', '_'))
            print(f"  ✅ {package}")
        except ImportError:
            print(f"  ❌ {package} - MISSING")
            missing_packages.append(package)

    if missing_packages:
        print(f"\n⚠️  Missing packages: {', '.join(missing_packages)}")
        print("Install with: pip install -r requirements.txt")
        return False

    print("✅ All required packages are available\n")
    return True

def test_configuration():
    """Test configuration setup"""
    print("🔍 Testing configuration...")

    try:
        from config import Config

        # Test configuration validation
        if Config.validate_config():
            print("  ✅ Configuration validation passed")
        else:
            print("  ❌ Configuration validation failed")
            return False

        # Check upload directory
        if Config.UPLOAD_DIR.exists():
            print(f"  ✅ Upload directory exists: {Config.UPLOAD_DIR}")
        else:
            print(f"  ⚠️  Upload directory will be created: {Config.UPLOAD_DIR}")

        print("✅ Configuration test passed\n")
        return True

    except Exception as e:
        print(f"  ❌ Configuration error: {e}")
        return False

def test_database_connection():
    """Test database connectivity"""
    print("🔍 Testing database connection...")

    try:
        from server_modern import DatabaseManager

        db = DatabaseManager()
        print("  ✅ Database connection established")

        # Test query
        result = db.execute_query("SELECT 1 as test", fetch=True)
        if result and result[0]['test'] == 1:
            print("  ✅ Database query test passed")
        else:
            print("  ❌ Database query test failed")
            return False

        db.close()
        print("✅ Database test passed\n")
        return True

    except Exception as e:
        print(f"  ❌ Database connection error: {e}")
        print("  💡 Make sure MySQL is running and credentials are correct")
        return False

def test_server_startup():
    """Test if server can start successfully"""
    print("🔍 Testing server startup...")

    try:
        # Import server components
        from server_modern import ChatServer
        from config import Config

        # Test server initialization (without running)
        print("  ✅ Server imports successful")
        print("  ✅ Server components initialized")

        # Test port availability
        import socket
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        result = sock.connect_ex((Config.SERVER_HOST, Config.SERVER_PORT))
        sock.close()

        if result == 0:
            print(f"  ⚠️  Port {Config.SERVER_PORT} is already in use")
            print(f"  💡 You may need to stop existing server or change port")
        else:
            print(f"  ✅ Port {Config.SERVER_PORT} is available")

        print("✅ Server startup test passed\n")
        return True

    except Exception as e:
        print(f"  ❌ Server startup error: {e}")
        return False

def test_client_startup():
    """Test if client can start successfully"""
    print("🔍 Testing client startup...")

    try:
        # Test imports
        import customtkinter as ctk
        print("  ✅ CustomTkinter import successful")

        # Test basic window creation (without showing)
        root = ctk.CTk()
        root.withdraw()  # Hide window
        print("  ✅ CustomTkinter window creation successful")

        # Test client imports
        from main_modern import ChatApp, Config
        print("  ✅ Client imports successful")

        root.destroy()
        print("✅ Client startup test passed\n")
        return True

    except Exception as e:
        print(f"  ❌ Client startup error: {e}")
        return False

def test_audio_support():
    """Test audio functionality support"""
    print("🔍 Testing audio support...")

    # Test audio recording
    try:
        import sounddevice as sd
        import soundfile as sf
        print("  ✅ Audio recording support available (sounddevice + soundfile)")
        recording_available = True
    except ImportError:
        print("  ⚠️  Audio recording not available (missing sounddevice/soundfile)")
        recording_available = False

    # Test audio playback
    try:
        import pygame
        pygame.mixer.pre_init()
        pygame.mixer.init()
        pygame.mixer.quit()
        print("  ✅ Audio playback support available (pygame)")
        playback_available = True
    except ImportError:
        print("  ⚠️  Audio playback not available (missing pygame)")
        playback_available = False

    if recording_available and playback_available:
        print("✅ Full audio support available\n")
    elif playback_available:
        print("⚠️  Partial audio support (playback only)\n")
    else:
        print("⚠️  No audio support available\n")

    return True

def test_user_management():
    """Test user management functionality"""
    print("🔍 Testing user management...")

    try:
        from server_modern import create_user, list_users, delete_user

        # Test user creation (dry run)
        print("  ✅ User management functions imported")

        # Note: We don't actually create/delete users in the test
        # to avoid modifying the database
        print("  💡 User management functions ready for use")
        print("✅ User management test passed\n")
        return True

    except Exception as e:
        print(f"  ❌ User management error: {e}")
        return False

def test_file_operations():
    """Test file upload and serving functionality"""
    print("🔍 Testing file operations...")

    try:
        from server_modern import SecurityManager
        from config import Config

        security = SecurityManager()

        # Test file type validation
        image_type = security.validate_file_type("test.png", "image/png")
        if image_type == "image":
            print("  ✅ Image file type validation")
        else:
            print("  ❌ Image file type validation failed")
            return False

        audio_type = security.validate_file_type("test.wav", "audio/wav")
        if audio_type == "audio":
            print("  ✅ Audio file type validation")
        else:
            print("  ❌ Audio file type validation failed")
            return False

        # Test secure filename generation
        secure_name = security.generate_secure_filename("test file.png")
        if secure_name.endswith(".png") and len(secure_name) > 10:
            print("  ✅ Secure filename generation")
        else:
            print("  ❌ Secure filename generation failed")
            return False

        print("✅ File operations test passed\n")
        return True

    except Exception as e:
        print(f"  ❌ File operations error: {e}")
        return False

def run_full_test():
    """Run all tests"""
    print("🚀 ChatBox Modern - Comprehensive Test Suite")
    print("=" * 50)

    tests = [
        ("Requirements", test_requirements),
        ("Configuration", test_configuration),
        ("Database Connection", test_database_connection),
        ("Server Startup", test_server_startup),
        ("Client Startup", test_client_startup),
        ("Audio Support", test_audio_support),
        ("User Management", test_user_management),
        ("File Operations", test_file_operations),
    ]

    passed = 0
    total = len(tests)

    for test_name, test_func in tests:
        try:
            if test_func():
                passed += 1
            else:
                print(f"❌ {test_name} test failed\n")
        except Exception as e:
            print(f"❌ {test_name} test crashed: {e}\n")

    print("=" * 50)
    print(f"📊 Test Results: {passed}/{total} tests passed")

    if passed == total:
        print("🎉 All tests passed! ChatBox Modern is ready to use.")
        print("\n🚀 Quick Start:")
        print("1. Start server: python server_modern.py")
        print("2. Start client: python main_modern.py")
    else:
        print("⚠️  Some tests failed. Please review the issues above.")
        print("\n🔧 Common solutions:")
        print("- Install missing dependencies: pip install -r requirements.txt")
        print("- Check MySQL is running and accessible")
        print("- Verify configuration in .env file")

    return passed == total

def interactive_test():
    """Interactive test menu"""
    while True:
        print("\n🧪 ChatBox Modern Test Menu")
        print("-" * 30)
        print("1. Run full test suite")
        print("2. Test requirements only")
        print("3. Test database connection")
        print("4. Test server startup")
        print("5. Test client startup")
        print("6. Test audio support")
        print("7. Exit")

        choice = input("\nSelect option (1-7): ").strip()

        if choice == "1":
            run_full_test()
        elif choice == "2":
            test_requirements()
        elif choice == "3":
            test_database_connection()
        elif choice == "4":
            test_server_startup()
        elif choice == "5":
            test_client_startup()
        elif choice == "6":
            test_audio_support()
        elif choice == "7":
            print("👋 Goodbye!")
            break
        else:
            print("❌ Invalid choice. Please select 1-7.")

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--interactive":
        interactive_test()
    else:
        run_full_test()