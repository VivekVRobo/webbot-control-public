"""Execution components for the ChatGPT full-capability automation engine."""

from .browser import BrowserController
from .controller import ChatGPTController
from .conversation_manager import (
    ConversationInfo,
    ConversationManager,
    ExportedConversation,
)
from .file_upload import (
    BatchUploadResult,
    FileUploadManager,
    UploadResult,
    UploadStatus,
)
from .model_switcher import (
    ModelCapabilities,
    ModelFamily,
    ModelSwitcher,
    SwitchResult,
)
from .recovery import (
    AuthenticationRequired,
    EngineFailure,
    FailureBudget,
    GenerationTimeout,
    RateLimitExceeded,
    RecoveryAction,
    RecoveryManager,
    UiIncompatible,
)
from .response_reader import (
    CodeBlock,
    ConversationSnapshot,
    ResponseMessage,
    ResponseReader,
    ResponseState,
)
from .selectors import ChatGPTSelectors, SelectorMatch, SelectorNotFound
from .session import SessionManager, SessionState
from .tool_controller import (
    CodeExecutionResult,
    ToolController,
    ToolExecutionState,
    ToolType,
    WebBrowsingResult,
)

__all__ = [
    "AuthenticationRequired",
    "BatchUploadResult",
    # Browser & Session
    "BrowserController",
    # Master Controller
    "ChatGPTController",
    # Selectors
    "ChatGPTSelectors",
    "CodeBlock",
    "CodeExecutionResult",
    "ConversationInfo",
    # Conversation Management
    "ConversationManager",
    "ConversationSnapshot",
    "EngineFailure",
    "ExportedConversation",
    "FailureBudget",
    # File Upload
    "FileUploadManager",
    "GenerationTimeout",
    "ModelCapabilities",
    "ModelFamily",
    # Model Switching
    "ModelSwitcher",
    "RateLimitExceeded",
    "RecoveryAction",
    # Recovery
    "RecoveryManager",
    "ResponseMessage",
    # Response Reading
    "ResponseReader",
    "ResponseState",
    "SelectorMatch",
    "SelectorNotFound",
    "SessionManager",
    "SessionState",
    "SwitchResult",
    # Tool Control
    "ToolController",
    "ToolExecutionState",
    "ToolType",
    "UiIncompatible",
    "UploadResult",
    "UploadStatus",
    "WebBrowsingResult",
]
