import sys
import time
import requests
from pathlib import Path

from config import global_settings as config


def llm_call(prompt, max_tokens=None, temperature=None):
    """
    Call the LLM via OpenRouter. Retries on HTTP failure.
    Defaults to NPC parameters from config if not specified.
    """
    headers = {
        "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    data = {
        "model":       config.MODEL_NAME,
        "messages":    [{"role": "user", "content": prompt}],
        "max_tokens":  max_tokens   if max_tokens   is not None else config.NPC_MAX_TOKENS,
        "temperature": temperature  if temperature  is not None else config.NPC_TEMPERATURE,
    }
    response = None
    for attempt in range(config.HTTP_RETRIES):
        response = requests.post(config.ENDPOINT, headers=headers, json=data)
        if response.status_code == 200:
            return response.json()["choices"][0]["message"]["content"].strip()
        logging.warning(f"LLM call failed (attempt {attempt+1}/{config.HTTP_RETRIES}): "
                        f"{response.status_code} — retrying in {config.HTTP_RETRY_DELAY}s...")
        time.sleep(config.HTTP_RETRY_DELAY)
    
    error_msg = response.text if response else "No response"
    raise Exception(f"LLM call failed after {config.HTTP_RETRIES} attempts: {error_msg}")


def strip_fences(text):
    """Strip markdown code fences from LLM output."""
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    return text.strip()


import json
import logging
from engine.validation import ValidationError

def llm_call_with_validation(prompt, validator_fn, label="LLM", max_tokens=None, temperature=None):
    """
    Call the LLM and validate the response using a validator function.
    Retries up to config.VALIDATION_RETRIES on failure.
    validator_fn should accept a dict and return (validated_data, fixes, details).
    """
    debug_info = {}
    for attempt in range(config.VALIDATION_RETRIES + 1):
        raw = strip_fences(llm_call(prompt, max_tokens=max_tokens, temperature=temperature))
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as e:
            logging.warning(f"[{label}] parse error (attempt {attempt+1}): {e}\n  Raw: {raw[:300]}")
            if attempt == config.VALIDATION_RETRIES:
                raise
            continue
        try:
            if validator_fn.__code__.co_argcount == 1:
                result = validator_fn(parsed)
            else:
                result = validator_fn(parsed) # Note: some validators take multiple args, caller should wrap them or use kwargs.
            # Actually, let's make it simpler. The caller can provide a lambda or wrapper.
            # Wait, the return is (data, fixes, details) or just data for sensory packet?
            # sensory validator returns (data, fixes, details) too!
            validated, fixes, details = result
            debug_info = {"raw": raw, "fixes": fixes, "details": details}
            return validated, debug_info
        except ValidationError as e:
            logging.warning(f"[{label}] validation error (attempt {attempt+1}): {e}")
            if attempt == config.VALIDATION_RETRIES:
                raise
    
    return None, debug_info
