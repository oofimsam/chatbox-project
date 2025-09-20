"""
ChatBox Modern - Simple Test Script
==================================
Basic functionality test for the modern ChatBox implementation
"""

import sys
import os

def test_imports():
    """Test if we can import all necessary modules"""
    print("Testing imports...")

    try:
        # Test basic imports
        import customtkinter
        print("  [OK] CustomTkinter")
    except ImportError as e:
        print(f"  [FAIL] CustomTkinter: {e}")
        return False

    try:
        import flask
        print("  [OK] Flask")
    except ImportError as e:
        print(f"  [FAIL] Flask: {e}")
        return False

    try:
        from config import Config
        print("  [OK] Config module")
    except ImportError as e:
        print(f"  [FAIL] Config module: {e}")
        return False

    return True

def test_config():
    """Test configuration"""
    print("Testing configuration...")

    try:
        from config import Config

        # Test basic config attributes
        assert hasattr(Config, 'SERVER_HOST')
        assert hasattr(Config, 'SERVER_PORT')
        assert hasattr(Config, 'DB_CONFIG')
        print("  [OK] Configuration attributes present")

        # Test config validation
        if Config.validate_config():
            print("  [OK] Configuration validation passed")
        else:
            print("  [WARN] Configuration validation failed (may need environment setup)")

        return True
    except Exception as e:
        print(f"  [FAIL] Configuration test: {e}")
        return False

def test_server_imports():
    """Test server module imports"""
    print("Testing server imports...")

    try:
        from server_modern import DatabaseManager, SecurityManager, MessageManager, SessionManager
        print("  [OK] Server components imported")
        return True
    except ImportError as e:
        print(f"  [FAIL] Server imports: {e}")
        return False

def test_client_imports():
    """Test client module imports"""
    print("Testing client imports...")

    try:
        from main_modern import ChatApp, ChatMessage, VoiceMessageWidget
        print("  [OK] Client components imported")
        return True
    except ImportError as e:
        print(f"  [FAIL] Client imports: {e}")
        return False

def test_security():
    """Test security functions"""
    print("Testing security functions...")

    try:
        from server_modern import SecurityManager

        security = SecurityManager()

        # Test password hashing
        password = "test123"
        hashed = security.hash_password(password)
        if security.verify_password(password, hashed):
            print("  [OK] Password hashing and verification")
        else:
            print("  [FAIL] Password verification failed")
            return False

        # Test username validation
        if security.validate_username("testuser"):
            print("  [OK] Username validation")
        else:
            print("  [FAIL] Username validation failed")
            return False

        return True
    except Exception as e:
        print(f"  [FAIL] Security test: {e}")
        return False

def run_tests():
    """Run all tests"""
    print("ChatBox Modern - Simple Test Suite")
    print("=" * 40)

    tests = [
        ("Imports", test_imports),
        ("Configuration", test_config),
        ("Server Imports", test_server_imports),
        ("Client Imports", test_client_imports),
        ("Security Functions", test_security),
    ]

    passed = 0
    total = len(tests)

    for test_name, test_func in tests:
        print(f"\n{test_name}:")
        try:
            if test_func():
                passed += 1
            else:
                print(f"  [FAIL] {test_name} test failed")
        except Exception as e:
            print(f"  [ERROR] {test_name} test crashed: {e}")

    print("\n" + "=" * 40)
    print(f"Test Results: {passed}/{total} tests passed")

    if passed == total:
        print("SUCCESS: All tests passed! Modern ChatBox is ready.")
        print("\nTo run the application:")
        print("1. Start server: python server_modern.py")
        print("2. Start client: python main_modern.py")
    else:
        print("WARNING: Some tests failed. Check the issues above.")
        print("\nCommon solutions:")
        print("- Install dependencies: pip install -r requirements.txt")
        print("- Check Python version (3.8+ required)")

    return passed == total

if __name__ == "__main__":
    run_tests()