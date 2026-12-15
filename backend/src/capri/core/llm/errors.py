class LLMUnavailableError(Exception):
    pass


class LLMNotConfiguredError(LLMUnavailableError):
    pass


class GatewayNotRunningError(LLMUnavailableError):
    """The gateway hasn't written its endpoint yet."""
