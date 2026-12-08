"""The ONE place that talks to the LLM. Works with any OpenAI-compatible endpoint
(Ollama locally, vLLM on Prayogshala, or a hosted API) - only .env changes."""
import json
import time

from openai import OpenAI

from . import tokens


class LLM:
    def __init__(self, settings, logger):
        self.s = settings
        self.log = logger
        self.client = OpenAI(base_url=settings.llm_base_url, api_key=settings.llm_api_key, timeout=300)
        self.max_overhead_seen = 0

    def chat(self, messages, *, purpose: str, temperature: float, max_tokens: int,
             json_mode: bool = True, budget: dict | None = None) -> dict:
        counted = tokens.count_messages(messages)
        kwargs = dict(model=self.s.model, messages=messages, temperature=temperature, max_tokens=max_tokens)
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        effort = self.s.reasoning_effort
        if effort == "auto":
            effort = "low" if "gpt-oss" in self.s.model else "none"
        if effort:
            kwargs["reasoning_effort"] = effort
        t0 = time.perf_counter()
        error, text, usage, finish = None, "", None, None
        for attempt in range(2):  # one retry for network hiccups
            try:
                resp = self.client.chat.completions.create(**kwargs)
                msg = resp.choices[0].message
                text = msg.content or ""
                finish = resp.choices[0].finish_reason
                if not text.strip() and msg.tool_calls:
                    # Some models (gpt-oss) answer through their own native tool-call channel even though
                    # we did not offer native tools. Convert it into our JSON format so the same checks apply.
                    tc = msg.tool_calls[0].function
                    name = tc.name.split(".")[-1]
                    try:
                        args = json.loads(tc.arguments or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    # gpt-oss sometimes WRAPS the real call: run(tool=view_schedule, args={...}),
                    # run(name=..., arguments=...) or commentary({...our whole JSON...}). Unwrap it.
                    if isinstance(args, dict) and ("tool" in args or "name" in args) and name in ("run", "commentary", "call", "tool"):
                        name = str(args.get("tool") or args.get("name"))
                        args = args.get("args") or args.get("arguments") or {}
                    elif isinstance(args, dict) and "intent" in args and ("action" in args or "reply" in args):
                        text = json.dumps(args)  # the model put our full JSON object inside the call
                        finish = "unwrapped_json"
                        usage = resp.usage
                        error = None
                        break
                    text = json.dumps({"intent": "other", "details": {}, "missing": [], "thought": "(native tool call)",
                                       "action": {"tool": name, "args": args}, "reply": None})
                    finish = "converted_tool_call"
                usage = resp.usage
                error = None
                break
            except Exception as e:  # noqa: BLE001 - we log and surface every failure
                error = f"{type(e).__name__}: {e}"
                time.sleep(1.0)
        latency_ms = round((time.perf_counter() - t0) * 1000)
        p_tok = getattr(usage, "prompt_tokens", None) or counted
        c_tok = getattr(usage, "completion_tokens", None) or tokens.count(text)
        overhead = (p_tok - counted) if usage else None
        if overhead is not None:
            self.max_overhead_seen = max(self.max_overhead_seen, overhead)
        cost = p_tok / 1e6 * self.s.price_in_per_m + c_tok / 1e6 * self.s.price_out_per_m
        self.log.log("llm_call", purpose=purpose, model=self.s.model, temperature=temperature,
                     max_tokens=max_tokens, counted_prompt_tokens=counted, prompt_tokens=p_tok,
                     completion_tokens=c_tok, template_overhead=overhead,
                     within_limit=(p_tok + max_tokens) <= self.s.context_limit,
                     finish_reason=finish, latency_ms=latency_ms, cost_usd=round(cost, 8), error=error,
                     output=text[:2000])
        return {"text": text, "error": error, "prompt_tokens": p_tok, "completion_tokens": c_tok,
                "latency_ms": latency_ms, "finish_reason": finish}
