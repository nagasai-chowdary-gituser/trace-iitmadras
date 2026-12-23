"""Thin wrapper around the OpenAI Responses API that counts usage."""
import os

import openai


class Model:
    def __init__(self, max_output_tokens):
        self.client = openai.OpenAI(max_retries=4, timeout=120)
        self.name = os.environ.get("OPENAI_MODEL") or "gpt-6.1-terra"
        self.effort = os.environ.get("OPENAI_REASONING_EFFORT") or None
        self.max_output_tokens = max_output_tokens
        self.carry_reasoning = True
        self.usage = {"model": self.name, "served_model": None, "reasoning_effort": self.effort, "model_calls": 0,
                      "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0, "total_tokens": 0}

    def ask(self, instructions, messages, tools, force=None):
        request = {"model": self.name, "instructions": instructions, "input": messages, "tools": tools,
                   "max_output_tokens": self.max_output_tokens, "store": False,
                   "tool_choice": {"type": "function", "name": force} if force else "auto"}
        if self.effort:
            request["reasoning"] = {"effort": self.effort}
        if self.carry_reasoning:
            request["include"] = ["reasoning.encrypted_content"]
        try:
            response = self.client.responses.create(**request)
        except openai.BadRequestError as exc:
            if not self.carry_reasoning or "encrypted" not in str(exc).lower():
                raise
            self.carry_reasoning = False  # model without reasoning support
            return self.ask(instructions, messages, tools, force)
        used = response.usage
        self.usage["served_model"] = response.model
        self.usage["model_calls"] += 1
        self.usage["input_tokens"] += used.input_tokens
        self.usage["output_tokens"] += used.output_tokens
        self.usage["total_tokens"] += used.total_tokens
        self.usage["cached_input_tokens"] += used.input_tokens_details.cached_tokens or 0
        self.usage["reasoning_tokens"] += used.output_tokens_details.reasoning_tokens or 0
        return response
