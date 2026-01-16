"""Test backend authentication"""
import sys
from loguru import logger
from src.backend.auth import AuthManager

logger.add("logs/test_auth.log")

def test_auth():
    print("\n=== Testing Backend Authentication ===\n")
    
    auth = AuthManager()
    
    print("1. Attempting login...")
    token = auth.login()
    
    if token:
        print(f"✅ Login successful!")
        print(f"Token: {token[:50]}...")
        
        print("\n2. Getting user info...")
        user = auth.get_user_info()
        print(f"✅ User: {user.get('name')} ({user.get('email')})")
        
        return True
    else:
        print("❌ Login failed!")
        return False

if __name__ == "__main__":
    success = test_auth()
    sys.exit(0 if success else 1)