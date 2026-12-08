"""All settings in one place. Values come from .env (or environment variables),
and can be overridden from the command line (see main.py / run_tests.py)."""
import os
from dataclasses import dataclass, field, fields
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _env(name, default, cast=str):
    v = os.getenv(name)
    return default if v in (None, "") else cast(v)


@dataclass
class Settings:
    # --- LLM (any OpenAI-compatible server: Ollama, vLLM on Prayogshala, Groq, OpenRouter...) ---
    llm_base_url: str = field(default_factory=lambda: _env("LLM_BASE_URL", "http://localhost:11434/v1"))
    llm_api_key: str = field(default_factory=lambda: _env("LLM_API_KEY", "ollama"))
    model: str = field(default_factory=lambda: _env("LLM_MODEL", "gpt-oss:20b"))   # main; gemma4:26b = comparison
    # Thinking models (gemma4, gpt-oss, qwen3...) spend hidden "reasoning" tokens that count against the
    # 400-token reply reserve. "none" switches thinking off; "" sends nothing (for servers without it).
    # "auto" -> low for gpt-oss (it can't fully switch off), none for others.
    reasoning_effort: str = field(default_factory=lambda: _env("REASONING_EFFORT", "auto"))
    # $ per 1M tokens, used only for cost estimates in reports (0 for a self-hosted model)
    price_in_per_m: float = field(default_factory=lambda: _env("PRICE_IN_PER_M", 0.0, float))
    price_out_per_m: float = field(default_factory=lambda: _env("PRICE_OUT_PER_M", 0.0, float))

    # --- Special challenge: small context window ---
    context_limit: int = 3000          # whole prompt + reply must fit here
    reply_reserve: int = 400           # tokens kept for the reply (= max_tokens)
    prompt_overhead: int = field(default_factory=lambda: _env("PROMPT_OVERHEAD", 40, int))  # chat-template tokens our counter can't see
    budget_strategy: str = field(default_factory=lambda: _env("BUDGET_STRATEGY", "priority"))  # priority | fifo

    # --- Prompting ---
    prompt_version: str = field(default_factory=lambda: _env("PROMPT_VERSION", "v2"))    # v1 | v2
    prompt_style: str = field(default_factory=lambda: _env("PROMPT_STYLE", "zero_shot"))  # zero_shot | few_shot
    temperature_action: float = field(default_factory=lambda: _env("TEMP_ACTION", 0.0, float))
    temperature_summary: float = 0.2
    max_repairs: int = 2               # how many times we re-ask the model after a bad JSON

    # --- Agent ---
    agent_mode: str = field(default_factory=lambda: _env("AGENT_MODE", "react"))  # react | baseline
    max_steps: int = 6                 # ReAct iterations per user turn
    max_tool_failures: int = 3         # stop calling a tool after this many failures in a row

    # --- Memory ---
    stm_strategy: str = field(default_factory=lambda: _env("STM_STRATEGY", "summary"))  # window | summary
    stm_window: int = field(default_factory=lambda: _env("STM_WINDOW", 4, int))       # turns (user+assistant pairs) kept verbatim
    ltm_mode: str = field(default_factory=lambda: _env("LTM_MODE", "paragraph"))  # paragraph (Method 2, default since 6 Dec) | rows (Method 1)
    ltm_retrieval: str = field(default_factory=lambda: _env("LTM_RETRIEVAL", "ranked"))  # ranked | recent
    ltm_top_k: int = 5
    # Method 3 = Method 2 + coded pre-requisites: required details per change, a saved form, code-computed
    # "missing", and a consistency check before any change (plan §11f, 6 Dec)
    prereq: str = field(default_factory=lambda: _env("PREREQ", "off"))   # off | on

    # --- Clock (fix #4, 6 Dec): the date comes from --date; the time of day from here ---
    now_time: str = field(default_factory=lambda: _env("NOW_TIME", ""))   # "HH:MM"; "" = the real clock
    same_day_cutoff_hours: float = field(default_factory=lambda: _env("SAME_DAY_CUTOFF_HOURS", 2.0, float))

    # --- Failure injection (for testing honesty / recovery) ---
    fail_rate: float = field(default_factory=lambda: _env("FAIL_RATE", 0.0, float))
    fail_tools: str = field(default_factory=lambda: _env("FAIL_TOOLS", ""))  # e.g. "book_class" -> always fails

    # --- Files ---
    db_path: str = field(default_factory=lambda: _env("DB_PATH", str(ROOT / "data" / "gym.db")))
    run_id: str = field(default_factory=lambda: _env("RUN_ID", "chat"))
    log_path: str = field(default_factory=lambda: _env("LOG_PATH", ""))  # default: logs/<run_id>.log

    def override(self, **kw):
        names = {f.name for f in fields(self)}
        for k, v in kw.items():
            if v is not None and k in names:
                setattr(self, k, type(getattr(self, k))(v))
        return self

    @property
    def log_file(self) -> str:
        return self.log_path or str(ROOT / "logs" / f"{self.run_id}.log")

    @property
    def input_budget(self) -> int:
        return self.context_limit - self.reply_reserve - self.prompt_overhead
