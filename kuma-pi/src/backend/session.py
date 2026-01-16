import json
import os
import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Dict, Any, Union

from src.core.logger import logger

class SessionManager:
    """
    Manages persistent conversation state and user preferences.
    Thread-safe implementation with file backing.
    """
    
    DEFAULT_PREFERENCES = {
        "volume": 0.7,
        "language": "en-IN",
        "speaker": "anushka",
        "led_enabled": False
    }
    
    INITIAL_STATS = {
        "total_conversations": 0,
        "total_messages": 0,
        "last_error": None
    }

    def __init__(self, session_file: str = "data/session.json"):
        """
        Initialize session manager.
        
        Args:
            session_file: Path to the JSON session file.
        """
        self.session_file = Path(session_file)
        self._lock = threading.Lock()
        
        # Ensure data directory exists
        self.session_file.parent.mkdir(parents=True, exist_ok=True)
        
        # Initialize default state in memory
        self._data = self._create_default_session()
        
        # Load from disk if exists
        self.load()

    def _create_default_session(self) -> Dict[str, Any]:
        """Create a default session structure."""
        return {
            "version": "1.0",
            "current_chat_id": None,
            "user_id": None,
            "jwt_token": None,
            "last_interaction": datetime.now(timezone.utc).isoformat(),
            "preferences": self.DEFAULT_PREFERENCES.copy(),
            "stats": self.INITIAL_STATS.copy()
        }

    def load(self) -> None:
        """
        Load session from file.
        Handles missing files and corruption.
        """
        with self._lock:
            if not self.session_file.exists():
                logger.info(f"Session file not found at {self.session_file}, creating new.")
                self._save_internal() # Save without re-acquiring lock
                return

            try:
                with open(self.session_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                # Validation / Migration
                if data.get("version") != "1.0":
                    logger.warning("Session version mismatch or invalid structure. Resetting/Migrating.")
                    # For now, just simplistic migration by merging with defaults
                    default = self._create_default_session()
                    # Preserve preferences if possible
                    if "preferences" in data and isinstance(data["preferences"], dict):
                        default["preferences"].update(data["preferences"])
                    # Preserve auth if possible
                    default["user_id"] = data.get("user_id")
                    default["jwt_token"] = data.get("jwt_token")
                    data = default
                    
                self._data = data
                logger.info("Session loaded successfully")

            except json.JSONDecodeError as e:
                logger.error(f"Corrupt session file: {e}")
                self._handle_corrupt_file()
            except Exception as e:
                logger.error(f"Failed to load session: {e}")
                # Fallback to defaults in memory, try to save later
                self._data = self._create_default_session()

    def _handle_corrupt_file(self) -> None:
        """Backup corrupt file and start fresh."""
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = self.session_file.with_suffix(f".corrupt.{timestamp}.bak")
            shutil.copy2(self.session_file, backup_path)
            logger.warning(f"Backed up corrupt session to {backup_path}")
            
            # Reset to defaults
            self._data = self._create_default_session()
            self._save_internal() # Save without re-acquiring lock
            
        except Exception as e:
            logger.error(f"Failed to handle corrupt session file: {e}")

    def _save_internal(self) -> None:
        """
        Internal save method that assumes lock is already held.
        Should only be called from within methods that have acquired self._lock.
        """
        try:
            # 1. Update timestamp
            self._data["last_interaction"] = datetime.now(timezone.utc).isoformat()
            
            # 2. Create backup if file exists
            if self.session_file.exists():
                backup_path = self.session_file.with_suffix(".bak")
                try:
                    shutil.copy2(self.session_file, backup_path)
                except Exception as e:
                    logger.warning(f"Failed to create session backup: {e}")

            # 3. Write to temp file then rename (atomicish)
            temp_file = self.session_file.with_suffix(".tmp")
            with open(temp_file, 'w', encoding='utf-8') as f:
                json.dump(self._data, f, indent=2)
            
            shutil.move(temp_file, self.session_file)
            logger.debug("Session saved")
            
        except Exception as e:
            logger.error(f"Failed to save session: {e}")
            # Don't crash, just log. InMemory state remains valid.

    def save(self) -> None:
        """
        Save current session to file with backup.
        Thread-safe public method.
        """
        with self._lock:
            self._save_internal()

    # --- Getters / Setters ---

    def get_current_chat_id(self) -> Optional[str]:
        return self._data.get("current_chat_id")

    def set_current_chat_id(self, chat_id: Optional[str]) -> None:
        """Set current chat ID and auto-save."""
        if chat_id and not isinstance(chat_id, str):
            logger.error("Invalid chat_id type")
            return
            
        with self._lock:
            self._data["current_chat_id"] = chat_id
        self.save()

    def start_new_session(self) -> None:
        """Clear current conversation context but keep auth."""
        logger.info("Starting new session (clearing chat context)")
        self.set_current_chat_id(None)

    def get_jwt_token(self) -> Optional[str]:
        return self._data.get("jwt_token")

    def set_jwt_token(self, token: str, user_id: str) -> None:
        """Update auth credentials."""
        with self._lock:
            self._data["jwt_token"] = token
            self._data["user_id"] = user_id
        self.save()

    def get_preferences(self) -> Dict[str, Any]:
        return self._data.get("preferences", self.DEFAULT_PREFERENCES).copy()

    def update_preference(self, key: str, value: Any) -> None:
        """Update a specific preference setting."""
        with self._lock:
            if "preferences" not in self._data:
                self._data["preferences"] = self.DEFAULT_PREFERENCES.copy()
            
            # Basic Type Validation (simplistic)
            if key == "volume" and not isinstance(value, (int, float)):
                logger.warning("Invalid volume type")
                return
            if key == "led_enabled" and not isinstance(value, bool):
                logger.warning("Invalid led_enabled type")
                return
                
            self._data["preferences"][key] = value
        self.save()

    def clear_session(self) -> None:
        """
        Clear all session data (Logout/Hard Reset).
        Keeps preferences.
        """
        logger.warning("Clearing session data")
        with self._lock:
            prefs = self._data.get("preferences", self.DEFAULT_PREFERENCES).copy()
            self._data = self._create_default_session()
            self._data["preferences"] = prefs
        self.save()

    def update_stats(self, key: str, increment: int = 1) -> None:
        """Helper to update statistics."""
        with self._lock:
             if "stats" not in self._data:
                 self._data["stats"] = self.INITIAL_STATS.copy()
             
             if key in self._data["stats"] and isinstance(self._data["stats"][key], int):
                 self._data["stats"][key] += increment
        self.save()

    def set_last_error(self, error_msg: Optional[str]) -> None:
        with self._lock:
            if "stats" not in self._data:
                self._data["stats"] = self.INITIAL_STATS.copy()
            self._data["stats"]["last_error"] = error_msg
        self.save()
