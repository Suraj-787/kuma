import sys
import asyncio
import argparse
import json
import time
from pathlib import Path
from typing import Optional

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

from config.settings import settings
from src.backend.auth import BackendAuth
from src.backend.client import BackendClient
from src.backend.session import SessionManager
from src.backend.streaming import SSEStreamHandler

# ANSI Colors
class Colors:
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'

def print_header(msg):
    print(f"\n{Colors.HEADER}{'='*60}\n{msg}\n{'='*60}{Colors.ENDC}")

def print_success(msg):
    # Replaced emoji with [OK]
    print(f"{Colors.GREEN}[OK] {msg}{Colors.ENDC}")

def print_error(msg):
    # Replaced emoji with [ERROR]
    print(f"{Colors.FAIL}[ERROR] {msg}{Colors.ENDC}")

def print_info(msg):
    # Replaced emoji with [INFO]
    print(f"{Colors.BLUE}[INFO] {msg}{Colors.ENDC}")

def print_warning(msg):
    # Replaced emoji with [WARN]
    print(f"{Colors.WARNING}[WARN] {msg}{Colors.ENDC}")

def test_auth():
    """Test Authentication Flow"""
    print_header("Testing Authentication")
    
    try:
        auth = BackendAuth(str(settings.backend_url))
        print_info(f"Logging in as {settings.user_email}...")
        
        result = auth.login(settings.user_email, settings.user_password)
        token = result.get("token")
        user = result.get("user", {})
        
        print(f"   User ID: {user.get('id')}")
        print(f"   Email:   {user.get('email')}")
        
        token_display = f"...{token[-8:]}" if token and len(token) > 8 else "None"
        print(f"   Token:   {Colors.CYAN}{token_display}{Colors.ENDC}")
        
        # Validate
        is_valid = auth.validate_token(token)
        print(f"   Valid:   {is_valid}")
        
        if is_valid:
            session = SessionManager()
            session.set_jwt_token(token, user.get("id"))
            print_success("Token saved to session")
        else:
            print_error("Token validation failed")
            
    except Exception as e:
        print_error(f"Auth failed: {e}")
        return False
    return True

async def test_stream(message: str, chat_id: Optional[str] = None):
    """Test Chat Streaming"""
    print_header("Testing Stream")
    
    session = SessionManager()
    token = session.get_jwt_token()
    
    if not token:
        print_warning("No token found. Attempting auto-login...")
        if not test_auth():
            return
        token = session.get_jwt_token()

    client = BackendClient(str(settings.backend_url), token)
    stream_handler = SSEStreamHandler()
    
    print_info(f"Sending: \"{message}\"")
    if chat_id:
        print_info(f"Chat ID: {chat_id}")

    start_time = time.time()

    # Callbacks
    def on_start(data):
        print(f"\n{Colors.GREEN}[START] Chat: {data.get('chatId')}{Colors.ENDC}")

    def on_text(text):
        print(text, end="", flush=True)

    def on_tool_call(data):
        print(f"\n{Colors.BLUE}[TOOL] {data.get('name')}{Colors.ENDC}: {json.dumps(data.get('args'))}")

    def on_tool_result(data):
        result_str = str(data.get('result'))
        if len(result_str) > 100:
            result_str = result_str[:100] + "..."
        print(f"\n{Colors.CYAN}[RESULT] {result_str}{Colors.ENDC}")

    def on_end():
        print(f"\n{Colors.GREEN}[END]{Colors.ENDC}")

    callbacks = {
        "on_start": on_start,
        "on_text": on_text,
        "on_tool_call": on_tool_call,
        "on_tool_result": on_tool_result,
        "on_end": on_end
    }

    try:
        response = await client.stream_message(message, chat_id=chat_id)
        
        print("\n--- Stream Output ---")
        result = stream_handler.process_stream(response, callbacks)
        print("\n---------------------")
        
        duration = time.time() - start_time
        print(f"Time: {duration:.2f}s")
        print(f"Full Text Length: {len(result['full_text'])}")
        print_success("Stream test completed")
        
        if result.get("chat_id"):
            session.set_current_chat_id(result["chat_id"])
            
    except Exception as e:
        print_error(f"Stream failed: {e}")
    finally:
        await client.aclose()

async def test_chats():
    """Test List Chats"""
    print_header("Testing Get Chats")
    
    session = SessionManager()
    token = session.get_jwt_token()
    
    if not token:
        print_error("No token found. Run 'auth' command first.")
        return

    client = BackendClient(str(settings.backend_url), token)
    
    try:
        result = await client.get_chats()
        chats = result.get("chats", [])
        
        print(f"Found {len(chats)} chats:")
        for chat in chats:
            updated = chat.get('updatedAt', '')[:10]
            title = chat.get('title') or 'Untitled'
            print(f"   [{Colors.CYAN}{chat.get('id')}{Colors.ENDC}] {Colors.BOLD}{title}{Colors.ENDC} ({updated})")
            
        print_success("Get chats successful")
        return chats
        
    except Exception as e:
        print_error(f"Get chats failed: {e}")
        return []
    finally:
        await client.aclose()

async def test_chat_details(chat_id: str):
    """Test Get Chat Details"""
    print_header(f"Testing Chat Details: {chat_id}")
    
    session = SessionManager()
    token = session.get_jwt_token()
    client = BackendClient(str(settings.backend_url), token)
    
    try:
        result = await client.get_chat(chat_id)
        chat = result.get("chat", {})
        messages = chat.get("messages", [])
        
        print(f"Title: {Colors.BOLD}{chat.get('title')}{Colors.ENDC}")
        print(f"Messages: {len(messages)}")
        print("-" * 40)
        
        for msg in messages:
            role = msg.get("role", "unknown")
            content = msg.get("content", "")
            
            color = Colors.GREEN if role == "user" else Colors.BLUE
            role_display = f"{color}{role.upper()}{Colors.ENDC}"
            
            print(f"{role_display}: {content}")
            if msg.get("toolCalls"):
                print(f"{Colors.WARNING}  [Tool Calls: {len(msg.get('toolCalls'))}]{Colors.ENDC}")
            print("-" * 20)
            
        print_success("Chat details successful")
        
    except Exception as e:
        print_error(f"Get chat details failed: {e}")
    finally:
        await client.aclose()

async def full_flow():
    """Run full integration flow"""
    print_header("Full Backend Integration Test")
    
    # 1. Auth (Sync)
    if not test_auth():
        return

    # 2. Stream new conversation
    print(f"\n{Colors.BOLD}[Step 2] Creating new conversation...{Colors.ENDC}")
    await test_stream("What's the weather like today?")
    
    session = SessionManager()
    chat_id = session.get_current_chat_id()
    
    if not chat_id:
        print_error("Failed to get chat_id from stream")
        return

    # 3. Follow up
    print(f"\n{Colors.BOLD}[Step 3] Sending follow-up...{Colors.ENDC}")
    await test_stream("What did I just ask?", chat_id=chat_id)

    # 4. Verify Context
    new_chat_id = session.get_current_chat_id()
    if new_chat_id == chat_id:
        print_success(f"Context maintained (Chat ID: {chat_id})")
    else:
        print_error(f"Context lost! Old: {chat_id}, New: {new_chat_id}")

    print_success("Full integration test passed!")

def main():
    parser = argparse.ArgumentParser(description="Kuma Pi Backend Test Utility")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    
    # Auth
    subparsers.add_parser("auth", help="Test authentication")
    
    # Stream
    stream_parser = subparsers.add_parser("stream", help="Test streaming")
    stream_parser.add_argument("message", help="Message to send")
    stream_parser.add_argument("--chat-id", help="Existing chat ID")
    
    # Chats
    subparsers.add_parser("chats", help="List chats")
    
    # Chat Details
    chat_parser = subparsers.add_parser("chat", help="Get chat details")
    chat_parser.add_argument("id", help="Chat ID")
    
    # Full Flow
    subparsers.add_parser("full-flow", help="Run complete test sequence")
    
    args = parser.parse_args()
    
    if args.command == "auth":
        test_auth()
    elif args.command == "stream":
        asyncio.run(test_stream(args.message, args.chat_id))
    elif args.command == "chats":
        asyncio.run(test_chats())
    elif args.command == "chat":
        asyncio.run(test_chat_details(args.id))
    elif args.command == "full-flow":
        asyncio.run(full_flow())
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
