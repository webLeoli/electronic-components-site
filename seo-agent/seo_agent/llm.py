"""Model router: picks the cheapest tier that can do a task, caches by input, keeps a
cost ledger and stops at the daily budget. DeepSeek and OpenAI both speak the OpenAI
chat-completions protocol, so one client class covers both."""
import hashlib
import json
import os
import time

from . import db as dbm


class BudgetExceeded(Exception):
    pass


class Router:
    def __init__(self, cfg, conn, run_id=None, client_factory=None):
        self.cfg, self.conn, self.run_id = cfg["llm"], conn, run_id
        self._factory = client_factory or self._openai_client
        self._clients = {}

    @staticmethod
    def _openai_client(base_url, api_key):
        from openai import OpenAI
        return OpenAI(base_url=base_url, api_key=api_key, max_retries=2, timeout=120)

    def tier_ready(self, tier):
        spec = self.cfg["tiers"].get(tier) or {}
        provider = self.cfg["providers"].get(spec.get("provider"), {})
        return bool(spec.get("model") and os.environ.get(provider.get("key_env", "")))

    def available(self, task):
        return any(self.tier_ready(t) for t in self._tiers(task))

    def _tiers(self, task):
        spec = self.cfg["tasks"][task]
        return [t for t in (spec["tier"], spec.get("fallback"), spec.get("escalate_to")) if t]

    def _client(self, provider):
        if provider not in self._clients:
            p = self.cfg["providers"][provider]
            self._clients[provider] = self._factory(p["base_url"], os.environ[p["key_env"]])
        return self._clients[provider]

    def spent_today(self):
        row = self.conn.execute(
            """SELECT COALESCE(SUM(cost_usd), 0), COALESCE(SUM(prompt_tokens + completion_tokens), 0)
               FROM llm_calls WHERE day=? AND cache_hit=0""", (time.strftime("%Y-%m-%d", time.gmtime()),)).fetchone()
        return row[0], row[1]

    def _cost(self, model, prompt, cached, completion):
        price = self.cfg.get("prices", {}).get(model)
        if not price:
            return None
        fresh = prompt - cached
        return (fresh * price["in"] + cached * price.get("cached_in", price["in"])
                + completion * price["out"]) / 1e6

    def _log(self, task, tier, spec, usage, cache_hit, ok):
        prompt = getattr(usage, "prompt_tokens", 0) or 0
        completion = getattr(usage, "completion_tokens", 0) or 0
        # DeepSeek reports cache hits at the top level, OpenAI under prompt_tokens_details
        cached = getattr(usage, "prompt_cache_hit_tokens", None)
        if cached is None:
            cached = getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0)
        cached = cached or 0
        self.conn.execute(
            "INSERT INTO llm_calls VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (dbm.now(), time.strftime("%Y-%m-%d", time.gmtime()), self.run_id, task, tier, spec["provider"],
             spec["model"], prompt, cached, completion, self._cost(spec["model"], prompt, cached, completion),
             int(cache_hit), int(ok)))
        self.conn.commit()

    def call(self, task, system, user, validate=None):
        """Run a task. `system` should be the stable instructions (it is the cacheable
        prefix), `user` the variable data. `validate(result)` returns an error string
        or None; a failed validation is retried once, then escalated to the next tier."""
        spec = self.cfg["tasks"][task]
        want_json = spec.get("json", False)
        tiers = [t for t in self._tiers(task) if self.tier_ready(t)]
        if not tiers:
            raise RuntimeError(f"任务 {task} 没有可用的模型(检查 API key 和 tiers 配置)")
        error = None
        for tier in tiers:
            model = self.cfg["tiers"][tier]
            key = hashlib.sha256(json.dumps([task, model["model"], system, user]).encode()).hexdigest()
            hit = self.conn.execute("SELECT response FROM llm_cache WHERE key=?", (key,)).fetchone()
            if hit:
                self._log(task, tier, model, None, cache_hit=True, ok=True)
                return json.loads(hit[0])
            for _ in range(2):
                cost, tokens = self.spent_today()
                if cost >= self.cfg["daily_budget_usd"] or tokens >= self.cfg["daily_token_cap"]:
                    raise BudgetExceeded(f"今日已用 ${cost:.2f} / {tokens} tokens,达到上限")
                kwargs = {"response_format": {"type": "json_object"}} if want_json else {}
                # newer OpenAI models take max_completion_tokens; DeepSeek takes max_tokens
                limit = self.cfg["providers"][model["provider"]].get("max_tokens_param", "max_tokens")
                kwargs[limit] = spec.get("max_tokens", 2000)
                try:
                    resp = self._client(model["provider"]).chat.completions.create(
                        model=model["model"], **kwargs,
                        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
                except Exception as e:  # provider rejected the request: try the next tier
                    error = f"API error: {e}"
                    self._log(task, tier, model, None, cache_hit=False, ok=False)
                    break
                text = resp.choices[0].message.content or ""
                try:
                    result = json.loads(text) if want_json else text
                    error = validate(result) if validate else None
                except ValueError as e:
                    result, error = None, f"invalid JSON: {e}"
                self._log(task, tier, model, resp.usage, cache_hit=False, ok=error is None)
                if error is None:
                    self.conn.execute("INSERT OR REPLACE INTO llm_cache VALUES (?,?,?)",
                                      (key, json.dumps(result), dbm.now()))
                    self.conn.commit()
                    return result
        raise RuntimeError(f"任务 {task} 在所有层级都未通过校验: {error}")
