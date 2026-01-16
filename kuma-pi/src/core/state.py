import threading
from typing import Dict, List, Callable, Optional, Any
from collections import defaultdict

from config.constants import AppState
from src.core.logger import logger, log_state_transition

class StateMachine:
    """
    Manages application state transitions and callbacks.
    Thread-safe implementation.
    """
    
    def __init__(self):
        """Initialize StateMachine with IDLE state."""
        self._current_state: AppState = AppState.IDLE
        self._lock = threading.Lock()
        
        # Define allowed transitions
        self._valid_transitions: Dict[AppState, List[AppState]] = {
            AppState.IDLE: [AppState.LISTENING, AppState.ERROR],
            AppState.LISTENING: [AppState.PROCESSING, AppState.ERROR, AppState.IDLE], # Idle allowed if cancelled
            AppState.PROCESSING: [AppState.THINKING, AppState.ERROR, AppState.IDLE],
            AppState.THINKING: [AppState.SPEAKING, AppState.ERROR, AppState.IDLE],
            AppState.SPEAKING: [AppState.IDLE, AppState.ERROR],
            AppState.ERROR: [AppState.IDLE] # Can recover to IDLE
        }
        
        # Callbacks storage: state -> { 'on_enter': [], 'on_exit': [] }
        self._callbacks: Dict[AppState, Dict[str, List[Callable]]] = defaultdict(
            lambda: {"on_enter": [], "on_exit": []}
        )
        
        logger.info(f"StateMachine initialized (State: {self._current_state.name})")

    def get_current_state(self) -> AppState:
        """Return current application state."""
        with self._lock:
            return self._current_state

    def can_transition(self, from_state: AppState, to_state: AppState) -> bool:
        """Check if transition is valid."""
        # Allow any state -> ERROR
        if to_state == AppState.ERROR:
            return True
            
        return to_state in self._valid_transitions.get(from_state, [])

    def transition_to(self, new_state: AppState) -> bool:
        """
        Transition to a new state if valid.
        Executes callbacks and logging.
        
        Returns:
            True if transition successful, False otherwise.
        """
        if not isinstance(new_state, AppState):
            raise ValueError(f"Invalid state type: {type(new_state)}")

        with self._lock:
            old_state = self._current_state
            
            if old_state == new_state:
                return True # No-op success
                
            if not self.can_transition(old_state, new_state):
                logger.warning(f"Invalid transition attempt: {old_state.name} -> {new_state.name}")
                return False
                
            # 1. Execute Exit Callbacks for Old State
            self._execute_callbacks(old_state, "on_exit")
            
            # 2. Update State
            self._current_state = new_state
            
            # 3. Log Transition
            log_state_transition(old_state, new_state)
            
            # 4. Execute Enter Callbacks for New State
            self._execute_callbacks(new_state, "on_enter")
            
            return True

    def register_callback(self, state: AppState, 
                        on_enter: Optional[Callable] = None, 
                        on_exit: Optional[Callable] = None) -> None:
        """
        Register callbacks for a specific state.
        
        Args:
            state: AppState to monitor
            on_enter: Function to call when entering state
            on_exit: Function to call when exiting state
        """
        with self._lock:
            if on_enter:
                self._callbacks[state]["on_enter"].append(on_enter)
            if on_exit:
                self._callbacks[state]["on_exit"].append(on_exit)
            
            logger.debug(f"Registered callbacks for {state.name}")

    def reset(self) -> None:
        """Force reset to IDLE state."""
        with self._lock:
            old_state = self._current_state
            self._current_state = AppState.IDLE
            
            logger.warning(f"Forced state reset: {old_state.name} -> IDLE")
            log_state_transition(old_state, AppState.IDLE)
            
            # Should we trigger enter/exit callbacks on reset?
            # Usually strict reset might want to trigger cleanup (exit old) and setup (enter idle).
            self._execute_callbacks(old_state, "on_exit")
            self._execute_callbacks(AppState.IDLE, "on_enter")

    def _execute_callbacks(self, state: AppState, callback_type: str) -> None:
        """Helper to execute callbacks safely."""
        funcs = self._callbacks[state].get(callback_type, [])
        for func in funcs:
            try:
                func()
            except Exception as e:
                logger.error(f"Error in {state.name} {callback_type} callback: {e}")

# Global instance
state_machine = StateMachine()

if __name__ == "__main__":
    # Simple test
    sm = state_machine
    print(f"Initial: {sm.get_current_state()}")
    sm.transition_to(AppState.LISTENING)
    print(f"Current: {sm.get_current_state()}")
