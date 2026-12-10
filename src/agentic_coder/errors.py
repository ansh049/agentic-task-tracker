"""Expected application errors surfaced by the CLI."""


class AgenticCoderError(Exception):
    """Base class for actionable pipeline errors."""


class ConfigurationError(AgenticCoderError):
    """Raised when local configuration is invalid or incomplete."""


class GatewayError(AgenticCoderError):
    """Raised when the model gateway cannot complete a request."""


class AgentOutputError(AgenticCoderError):
    """Raised when an agent response does not match its contract."""


class WorkspaceError(AgenticCoderError):
    """Raised when workspace access would be unsafe or ambiguous."""


class HarnessError(AgenticCoderError):
    """Raised when a bounded local command cannot be executed."""


class LoopLimitError(AgenticCoderError):
    """Raised when tests still fail after all configured iterations."""
