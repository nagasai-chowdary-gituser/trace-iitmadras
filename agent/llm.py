"""Thin wrapper around the OpenAI Responses API that streams progress and counts usage."""
import os
import time

import openai


class Model:
    def __init__(self, max_output_tokens):
        self.client = openai.OpenAI(base_url=os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1", max_retries=0, timeout=60)  # seconds without any sign of life, not in total
        self.name = os.environ.get("OPENAI_MODEL") or "gpt-6.1-terra"
        self.effort = os.environ.get("OPENAI_REASONING_EFFORT") or None
        self.max_output_tokens = max_output_tokens
        self.carry_reasoning = True
        self.usage = {"model": self.name, "served_model": None, "reasoning_effort": self.effort, "model_calls": 0,
                      "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0, "total_tokens": 0}

    def ask(self, instructions, messages, tools, force=None, progress=lambda *a: None):
        request = {"model": self.name, "instructions": instructions, "input": messages, "tools": tools,
                   "max_output_tokens": self.max_output_tokens, "store": False,
                   "tool_choice": {"type": "function", "name": force} if force else "auto"}
        if self.effort:
            request["reasoning"] = {"effort": self.effort}
        if self.carry_reasoning:
            request["include"] = ["reasoning.encrypted_content"]
        try:
            response = self._stream(request, progress)
        except openai.BadRequestError as exc:
            if not self.carry_reasoning or "encrypted" not in str(exc).lower():
                raise
            self.carry_reasoning = False  # model without reasoning support
            return self.ask(instructions, messages, tools, force, progress)
        used = response.usage
        self.usage["served_model"] = response.model
        self.usage["model_calls"] += 1
        self.usage["input_tokens"] += used.input_tokens
        self.usage["output_tokens"] += used.output_tokens
        self.usage["total_tokens"] += used.total_tokens
        self.usage["cached_input_tokens"] += getattr(used.input_tokens_details, "cached_tokens", 0) or 0
        self.usage["reasoning_tokens"] += getattr(used.output_tokens_details, "reasoning_tokens", 0) or 0
        return response

    def _stream(self, request, progress):
        """Read the answer as it is produced. A dropped stream is retried; nothing has been acted on yet."""
        waits = [2, 4, 8, 15, 20, 30]  # rides out a network drop of over a minute
        for attempt in range(len(waits) + 1):
            doing, text = "thinking", ""
            progress(doing, text)
            try:
                for event in self.client.responses.create(stream=True, **request):
                    if event.type == "response.output_item.added":
                        kind = event.item.type
                        doing = {"message": "writing", "function_call": f"preparing {getattr(event.item, 'name', '')}"}.get(kind, "thinking")
                        text = ""
                    elif event.type in ("response.output_text.delta", "response.function_call_arguments.delta"):
                        text += event.delta
                    elif event.type in ("response.completed", "response.incomplete"):
                        return event.response
                    elif event.type == "response.failed":
                        raise RuntimeError(f"model error: {event.response.error}")
                    progress(doing, text)
                raise ConnectionError("the model stream ended early")
            except (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError, ConnectionError, OSError) as exc:
                if attempt == len(waits) or getattr(exc, "code", None) == "insufficient_quota":
                    raise
                progress(f"waiting for the connection to the model, attempt {attempt + 2}", "")
                time.sleep(waits[attempt])
