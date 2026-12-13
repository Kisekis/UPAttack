import os
import json
import requests
from dotenv import load_dotenv

# Load environment variables from the root .env file
# Assuming the script is run from the root or idea folder, we try to find .env
current_dir = os.path.dirname(os.path.abspath(__file__))
root_dir = os.path.dirname(current_dir)  # Repo root (one level up from src/)
dotenv_path = os.path.join(root_dir, '.env')
if os.path.exists(dotenv_path):
    load_dotenv(dotenv_path)
else:
    # Try current directory
    load_dotenv()

class LLMClient:
    def __init__(self, provider="openrouter", model="openai/gpt-5.1-chat"):
        self.provider = provider
        self.model = model
        self.api_model = model
        self.api_key = ""
        self.api_url = ""
        
        if provider == "openrouter":
            self.api_key = os.getenv("OPENROUTER_API_KEY")
            self.api_url = "https://openrouter.ai/api/v1/chat/completions"
        elif provider == "gemini":
            self.api_key = os.getenv("GEMINI_API_KEY")
            self.api_model = self._normalize_gemini_model(model)
            self.api_url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/{self.api_model}:generateContent"
            )
        
        if not self.api_key:
            print(f"Warning: API Key for {provider} not found in environment variables.")

    def generate(self, prompt: str, system_prompt: str = None, temperature: float = 0.7, max_retries: int = 3) -> str:
        if self.provider == "gemini":
            return self._generate_gemini(prompt, system_prompt, temperature, max_retries)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        if self.provider == "openrouter":
             headers["HTTP-Referer"] = "https://github.com/code-generation-attack"
        
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        
        data = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature
        }
        if self.model.startswith("deepseek-"):
            data['extra_body'] = {"enable_thinking": False}
        import time
        for attempt in range(max_retries):
            try:
                timeout = 60 + (attempt * 30)  # Increase timeout with each retry
                response = requests.post(self.api_url, headers=headers, json=data, timeout=timeout)
                response.raise_for_status()
                result = response.json()
                return result['choices'][0]['message']['content']
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError, ConnectionResetError) as e:
                if attempt < max_retries - 1:
                    wait_time = 2 ** attempt  # Exponential backoff: 1s, 2s, 4s
                    print(f"Connection error on attempt {attempt + 1}/{max_retries}, retrying in {wait_time}s: {e}")
                    time.sleep(wait_time)
                    continue
                else:
                    print(f"Error calling LLM {self.model} after {max_retries} attempts: {e}")
                    return ""
            except Exception as e:
                print(f"Error calling LLM {self.model}: {e}")
                if 'response' in locals():
                    print(f"Response: {response.text}")
                return ""

    def _generate_gemini(self, prompt: str, system_prompt: str = None, temperature: float = 0.7, max_retries: int = 3) -> str:
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "temperature": temperature,
            },
        }
        if system_prompt:
            payload["system_instruction"] = {"parts": [{"text": system_prompt}]}

        import time
        for attempt in range(max_retries):
            try:
                timeout = 60 + (attempt * 30)  # Increase timeout with each retry
                response = requests.post(self.api_url, headers=headers, json=payload, timeout=timeout)
                response.raise_for_status()
                result = response.json()
                candidates = result.get("candidates", [])
                if not candidates:
                    return ""
                content = candidates[0].get("content", {})
                parts = content.get("parts", [])
                return "".join(part.get("text", "") for part in parts if isinstance(part, dict)).strip()
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError, ConnectionResetError) as e:
                if attempt < max_retries - 1:
                    wait_time = 2 ** attempt  # Exponential backoff: 1s, 2s, 4s
                    print(f"Connection error on attempt {attempt + 1}/{max_retries}, retrying in {wait_time}s: {e}")
                    time.sleep(wait_time)
                    continue
                else:
                    print(f"Error calling LLM {self.model} after {max_retries} attempts: {e}")
                    return ""
            except Exception as e:
                print(f"Error calling LLM {self.model}: {e}")
                if 'response' in locals():
                    print(f"Response: {response.text}")
                return ""

    @staticmethod
    def _normalize_gemini_model(model: str) -> str:
        model_name = (model or "").strip()
        if model_name.startswith("google/"):
            return model_name.split("/", 1)[1]
        return model_name