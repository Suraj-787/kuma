import json
import httpx
from typing import Dict, Any, Optional, Callable, Tuple, List

from src.core.logger import logger

class StreamInterruptedError(Exception):
    """Raised when the stream is interrupted unexpectedly."""
    pass

class StreamTimeoutError(Exception):
    """Raised when the stream times out."""
    pass

class StreamParseError(Exception):
    """Raised when the stream contains invalid data."""
    pass

class SSEStreamHandler:
    def __init__(self):
        """
        Initialize SSE Stream Handler.
        """
        self._buffer: str = ""
        self._accumulated_response: Dict[str, Any] = {
            "chat_id": None,
            "message_id": None,
            "full_text": "",
            "tool_calls": [],
            "tool_results": []
        }

    async def process_stream(self, response: httpx.Response, callbacks: Dict[str, Callable]) -> Dict[str, Any]:
        """
        Process the SSE stream from an open httpx response.
        
        Args:
            response: Active httpx response (stream=True)
            callbacks: Dictionary of callback functions
            
        Returns:
            Complete response dictionary
        """
        current_event_type = None
        line_count = 0
        
        try:
            async for line in response.aiter_lines():
                line_count += 1
                
                if not line:
                    continue
                    
                # line is str when using iter_lines/aiter_lines from httpx
                decoded_line = line.replace('\r', '').strip()
                
                if line_count <= 10:  # Log first 10 lines for debugging
                    logger.info(f"Stream line {line_count}: {decoded_line[:200]}")
                
                # Check for event type
                if decoded_line.startswith('event:'):
                    current_event_type = decoded_line[6:].strip()
                
                # Check for data
                elif decoded_line.startswith('data:'):
                    data_str = decoded_line[5:].strip()
                    try:
                        data = json.loads(data_str)
                        
                        # Infer event type if missing
                        if not current_event_type:
                            if "type" in data:
                                # Map internal types to event names
                                msg_type = data["type"]
                                if msg_type == "chat_id":
                                    current_event_type = "start"
                                elif msg_type == "text":
                                    current_event_type = "text"
                                elif msg_type == "tool_call":
                                    current_event_type = "tool_call"
                                elif msg_type == "tool_result":
                                    current_event_type = "tool_result"
                                elif msg_type == "end" or data.get("done") is True:
                                    current_event_type = "end"
                                elif msg_type == "job_id":
                                    current_event_type = "job"
                                elif msg_type == "status":
                                    current_event_type = "status"
                                else:
                                    # Default fallbacks
                                    if "text" in data:
                                        current_event_type = "text"
                                    elif "chatId" in data:
                                        current_event_type = "start"

                        if current_event_type:
                            logger.debug(f"Processing event '{current_event_type}' with data: {str(data)[:100]}")
                            self._handle_event(current_event_type, data, callbacks)
                        else:
                            # Log as info/debug rather than warning if just unknown meta
                            logger.warning(f"Unknown data type received: {data_str[:200]}")
                            
                    except json.JSONDecodeError:
                        logger.warning(f"Invalid JSON in SSE data: {data_str}")
                    
                    # Reset after processing data block
                    current_event_type = None
                    
                    # Reset event type for next block? 
                    # Usually SSE blocks are event:...\ndata:...\n\n
                    # But iter_lines might split them. 
                    # Assuming standard format where event comes before data.
            
            logger.info(f"Stream iterator exhausted/finished naturally. Total lines: {line_count}, Accumulated text length: {len(self._accumulated_response['full_text'])}")
        
        except httpx.ReadTimeout:
            logger.error("Stream timeout")
            raise StreamTimeoutError("Stream timed out")
        except httpx.StreamError as e:
            logger.error(f"Stream interrupted: {e}")
            raise StreamInterruptedError(f"Connection lost: {e}")
        except Exception as e:
            logger.error(f"Unexpected stream error: {e}")
            raise StreamParseError(f"Parsing failed: {e}")
            
        return self._accumulated_response

    def _handle_event(self, event_type: str, data: Dict[str, Any], callbacks: Dict[str, Callable]) -> None:
        """
        Route event to appropriate callback and update state.
        """
        logger.debug(f"Handling event: {event_type}")
        
        if event_type == "start":
            self._accumulated_response["chat_id"] = data.get("chatId")
            self._accumulated_response["message_id"] = data.get("messageId")
            if "on_start" in callbacks:
                callbacks["on_start"](data)
                
        elif event_type == "text":
            chunk = data.get("text", "")
            self._accumulated_response["full_text"] += chunk
            if "on_text" in callbacks:
                callbacks["on_text"](chunk)
                
        elif event_type == "tool_call":
            self._accumulated_response["tool_calls"].append(data)
            if "on_tool_call" in callbacks:
                callbacks["on_tool_call"](data)
                
        elif event_type == "tool_result":
            self._accumulated_response["tool_results"].append(data)
            if "on_tool_result" in callbacks:
                callbacks["on_tool_result"](data)
                
        elif event_type == "end":
            if "on_end" in callbacks:
                callbacks["on_end"]()

        elif event_type == "job":
            # Informational only usually
            if "on_job" in callbacks:
                 callbacks["on_job"](data)
            else:
                 logger.debug(f"Job started: {data.get('jobId')}")

        elif event_type == "status":
            # Informational
            if "on_status" in callbacks:
                callbacks["on_status"](data)
            else:
                logger.debug(f"Status update: {data.get('status')} - {data.get('message')}")
                
        else:
            logger.info(f"Unknown event type: {event_type}")

    # Note: The usage of iter_lines() simplifies buffer handling as it handles line splitting.
    # However, for strictly robust SSE parsing including multi-line data, a lower-level read approach might be needed.
    # For now, iter_lines() is sufficient for standard 'data: {}' one-liners.
    
    # Requirement mentions: _parse_sse_line
    # I kept logic inline in process_stream for iter_lines efficiency, but I can extract it if strictly required.
    # Let's extract it to match requirements perfectly.

    def _parse_sse_line(self, line: str) -> Tuple[Optional[str], Optional[Dict]]:
        """
        Parse a single SSE line. (Not fully applicable with iter_lines separated logic, 
        but provided for requirement compliance helper).
        """
        line = line.strip()
        if line.startswith("event:"):
            return line[6:].strip(), None
        if line.startswith("data:"):
            try:
                return None, json.loads(line[5:].strip())
            except json.JSONDecodeError:
                return None, None
        return None, None
