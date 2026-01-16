import httpx
from typing import Optional, List, Dict, Any, Union
import asyncio
from httpx import Response

from config.settings import settings
from config.constants import BACKEND_TIMEOUT
from src.core.logger import logger, log_api_call
from src.backend.auth import BackendAuth

class BackendError(Exception):
    """Raised when backend returns 500+ error."""
    pass

class NotFoundError(Exception):
    """Raised when resource is not found (404)."""
    pass

class AuthenticationError(Exception):
    """Raised when authentication fails (401)."""
    pass

class BackendClient:
    def __init__(self, backend_url: str, jwt_token: Optional[str] = None):
        """
        Initialize Backend Client.
        
        Args:
            backend_url: Base URL of the backend
            jwt_token: Initial JWT token (can be None)
        """
        self.backend_url = backend_url.rstrip('/')
        self.jwt_token = jwt_token
        self.timeout = BACKEND_TIMEOUT
        
        # We need both AsyncClient for normal ops and BackendAuth (sync) for re-login fallback?
        # Actually BackendAuth uses httpx.Client (sync). 
        # Since we are inside an async client, calling sync code blocking the loop is bad,
        # but for login retry occasionally it might be acceptable or we should run it in executor.
        # Alternatively, assume we can just do a quick sync call.
        
        self.client = httpx.AsyncClient(timeout=self.timeout)
        logger.info(f"BackendClient initialized (URL: {self.backend_url})")

    def set_token(self, token: str) -> None:
        """Update the JWT token."""
        self.jwt_token = token
        logger.debug(f"Token updated: {token[:8]}...")

    def _prepare_headers(self) -> Dict[str, str]:
        """Prepare Authorization header."""
        headers = {}
        if self.jwt_token:
            headers["Authorization"] = f"Bearer {self.jwt_token}"
        return headers

    def _handle_response_error(self, response: Response) -> None:
        """Check status and raise exceptions."""
        if response.status_code == 401:
            raise AuthenticationError(f"Unauthorized: {response.text}")
        elif response.status_code == 404:
            raise NotFoundError(f"Resource not found: {response.url}")
        elif response.status_code >= 500:
            raise BackendError(f"Server error: {response.status_code}")
        
        response.raise_for_status()

    async def _attempt_relogin(self) -> bool:
        """
        Attempt to re-login using credentials from settings.
        Returns True if successful.
        """
        logger.info("Function: _attempt_relogin triggered due to 401.")
        try:
            # Run sync login in thread to avoid blocking loop
            # Using standard asyncio.to_thread if python 3.9+, or loop.run_in_executor
            
            def sync_login():
                auth = BackendAuth(self.backend_url)
                return auth.login(settings.user_email, settings.user_password)
            
            data = await asyncio.to_thread(sync_login)
            
            if "token" in data:
                self.set_token(data["token"])
                logger.info("Re-authentication successful")
                return True
            return False
            
        except Exception as e:
            logger.error(f"Re-login failed: {e}")
            return False

    async def stream_message(self, message: str, chat_id: Optional[str] = None, 
                           agent_type: str = "router") -> Response:
        """
        Send message and get SSE stream response.
        """
        url = f"{self.backend_url}/api/chat/stream"
        
        # Construct form data (NOT JSON)
        data = {
            "message": message,
            "agentType": agent_type
        }
        if chat_id:
            data["chatId"] = chat_id
            
        # Headers (no Content-Type set manually for multipart usually, but here we use data=...)
        # Wait, requirement says "FormData: {...}". In httpx 'data=dict' sends form-urlencoded.
        # 'files=...' sends multipart.
        # If backend explicitly needs multipart, we might need a workaround if it rejects urlencoded.
        # But commonly 'FormData' spans both. Let's start with data=dict.
        
        attempt = 0
        max_retries = 3
        
        while attempt < max_retries:
            try:
                headers = self._prepare_headers()
                
                # Use longer timeout for streaming
                request_timeout = httpx.Timeout(60.0, connect=10.0)
                
                print(f"[DEBUG] POST {url} (Data: {data})")
                req = self.client.build_request("POST", url, data=data, headers=headers, timeout=request_timeout)
                response = await self.client.send(req, stream=True)
                print(f"[DEBUG] Response Status: {response.status_code}")
                
                # Handle Auth specifically to retry
                if response.status_code == 401:
                    print("[DEBUG] 401 Unauthorized")
                    await response.aclose()
                    if attempt == 0: # Only retry auth once per call
                        if await self._attempt_relogin():
                            attempt += 1 # Retry with new token
                            continue
                    raise AuthenticationError("Authentication failed")
                
                # Other errors
                if response.status_code >= 500: # Retry 500s
                    print(f"[DEBUG] Server Error {response.status_code}")
                    await response.aclose()
                    attempt += 1
                    await asyncio.sleep(1)
                    continue
                    
                self._handle_response_error(response)
                log_api_call(url, "POST", 0, str(response.status_code))
                print("[DEBUG] Stream connected, returning response")
                return response

            except (httpx.ConnectError, httpx.ReadTimeout) as e:
                logger.warning(f"Connection error to {url}: {e}. Retry {attempt+1}")
                attempt += 1
                await asyncio.sleep(2**attempt)
                
        raise ConnectionError(f"Failed to stream message after {max_retries} retries")

    async def get_chats(self) -> List[Dict]:
        """Get all user chats."""
        url = f"{self.backend_url}/api/chat"
        return await self._get_json(url, timeout=10.0)

    async def get_chat(self, chat_id: str) -> Dict:
        """Get specific chat details."""
        url = f"{self.backend_url}/api/chat/{chat_id}"
        return await self._get_json(url, timeout=15.0)

    async def delete_chat(self, chat_id: str) -> bool:
        """Delete a chat."""
        url = f"{self.backend_url}/api/chat/{chat_id}"
        
        attempt = 0
        while attempt < 2:
            try:
                headers = self._prepare_headers()
                response = await self.client.delete(url, headers=headers, timeout=10.0)
                
                if response.status_code == 401:
                    if await self._attempt_relogin():
                        attempt += 1
                        continue
                    raise AuthenticationError("Auth failed")
                    
                self._handle_response_error(response)
                return True
                
            except httpx.ConnectError:
                attempt += 1
                await asyncio.sleep(1)
                
        raise ConnectionError("Failed to delete chat")

    async def _get_json(self, url: str, timeout: float = 10.0) -> Any:
        """Helper for GET JSON requests with standard retry logic."""
        attempt = 0
        max_retries = 3
        
        while attempt < max_retries:
            try:
                headers = self._prepare_headers()
                response = await self.client.get(url, headers=headers, timeout=timeout)
                
                if response.status_code == 401:
                    if attempt == 0 and await self._attempt_relogin():
                        attempt += 1
                        continue
                    raise AuthenticationError("Auth failed")
                    
                if response.status_code >= 500:
                    attempt += 1
                    await asyncio.sleep(1)
                    continue

                self._handle_response_error(response)
                log_api_call(url, "GET", response.elapsed.total_seconds(), str(response.status_code))
                return response.json()
                
            except httpx.RequestError as e:
                attempt += 1
                await asyncio.sleep(1)
                if attempt == max_retries:
                    raise ConnectionError(f"Request failed: {e}")
        
        raise BackendError("Max retries exceeded")

    async def aclose(self):
        """Close async client."""
        await self.client.aclose()
