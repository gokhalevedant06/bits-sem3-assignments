"""Token counting. We count with tiktoken's o200k_base encoding (the gpt-4o / gpt-oss family).
Other models split text a little differently, so the LLM server's own count is also logged and
the difference is absorbed by Settings.prompt_overhead (see budget.py)."""
import tiktoken

_ENC = tiktoken.get_encoding("o200k_base")
PER_MESSAGE = 4  # role markers / separators added by chat templates


def count(text: str) -> int:
    return len(_ENC.encode(text or ""))


def count_messages(messages) -> int:
    return sum(count(m["content"]) + PER_MESSAGE for m in messages) + 2


def truncate(text: str, max_tokens: int) -> str:
    ids = _ENC.encode(text or "")
    if len(ids) <= max_tokens:
        return text
    return _ENC.decode(ids[: max(0, max_tokens - 3)]) + " …"
