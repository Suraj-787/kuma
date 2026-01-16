import httpx
import time
import base64
import json
from typing import Dict, Any, Optional

from src.core.logger import logger

class InvalidCredentialsError(Exception):
    """Raised when authentication fails."""
    pass

class BackendError(Exception):
    """Raised when backend server returns 500+."""
    pass

class ResponseError(Exception):
    """Raised when response is invalid."""
    pass

class BackendAuth:
    def __init__(self, backend_url: str):
        """
        Initialize Backend Authentication client.
        
        Args:
            backend_url: Base URL of the backend (e.g., http://localhost:3000)
        """
        self.backend_url = backend_url.rstrip('/')
        self.client = httpx.Client(timeout=30.0)
        logger.info(f"BackendAuth initialized with URL: {self.backend_url}")

    def login(self, email: str, password: str) -> Dict[str, Any]:
        """
        Authenticate user and return user info + token.
        
        Args:
            email: User email
            password: User password
            
        Returns:
            Dict containing "user" (dict) and "token" (str)
        """
        url = f"{self.backend_url}/api/auth/login"
        
        try:
            logger.info(f"Attempting login for user: {email}")
            
            response = self.client.post(
                url,
                json={"email": email, "password": password},
                headers={"Content-Type": "application/json"}
            )
            
            if response.status_code == 401:
                logger.warning(f"Login failed for {email}: Invalid credentials")
                raise InvalidCredentialsError("Invalid email or password")
            elif response.status_code >= 500:
                logger.error(f"Backend error during login: {response.status_code}")
                raise BackendError(f"Server error: {response.status_code}")
                
            response.raise_for_status()
            
            data = response.json()
            if "token" not in data:
                logger.error("Login response missing token")
                raise ResponseError("Invalid login response: missing token")
                
            logger.info("Login successful")
            return data
            
        except httpx.RequestError as e:
            logger.error(f"Login connection error: {e}")
            raise ConnectionError(f"Failed to connect to backend: {e}")
        except json.JSONDecodeError:
            logger.error("Invalid JSON response from login")
            raise ResponseError("Invalid JSON response")

    def validate_token(self, token: str) -> bool:
        """
        Check if JWT token is valid (not expired).
        Does NOT verify signature (client-side check).
        
        Args:
            token: JWT token string
            
        Returns:
            True if token is structured correctly and not expired.
        """
        try:
            # JWT format: header.payload.signature
            parts = token.split('.')
            if len(parts) != 3:
                logger.debug("Token validation failed: Invalid format")
                return False
                
            # Decode payload (2nd part)
            payload_b64 = parts[1]
            
            # Add padding if needed
            padding = len(payload_b64) % 4
            if padding:
                payload_b64 += '=' * (4 - padding)
                
            payload_json = base64.urlsafe_b64decode(payload_b64).decode('utf-8')
            payload = json.loads(payload_json)
            
            # Check expiry
            exp = payload.get('exp')
            if not exp:
                logger.debug("Token has no expiry")
                return True # No expiry means valid indefinitely? Or invalid? Assuming valid.
                
            now = time.time()
            is_valid = exp > now
            
            if not is_valid:
                logger.debug(f"Token expired at {exp} (now: {now})")
            
            return is_valid
            
        except Exception as e:
            logger.error(f"Token validation error: {e}")
            return False

    def refresh_token(self, current_token: str) -> str:
        """
        Refresh the authentication token. 
        Kuma backend currently does not document a refresh endpoint.
        
        Args:
            current_token: The current expiring token
            
        Returns:
            New token string
            
        Raises:
            NotImplementedError: If automatic refresh is not supported
        """
        # Docs do not specify a refresh endpoint.
        # Since we cannot store credentials effectively in this class safely 
        # (requirement 3: "Don't store credentials in this class"),
        # we cannot auto-relogin here.
        
        logger.warning("Token refresh requested but not supported/implemented without credentials.")
        raise NotImplementedError("Token refresh not implemented. Please login again.")

    def close(self):
        """Close the httpx client."""
        self.client.close()
