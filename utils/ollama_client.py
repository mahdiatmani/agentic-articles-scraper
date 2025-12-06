"""
Ollama client for LLM interactions.
Supports both text-only and vision models.
"""

import base64
import httpx
from pathlib import Path


class OllamaClient:
    def __init__(self, base_url: str = "http://localhost:11434", model: str = "llama3.2-vision"):
        """
        Initialize Ollama client.
        
        Args:
            base_url: Ollama server URL (default: http://localhost:11434)
            model: Model to use. For vision tasks, use 'llava' or 'llama3.2-vision'
        """
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.client = httpx.Client(timeout=120.0)

    def generate(self, prompt: str, images: list[str] | None = None) -> str:
        """
        Generate a response from the LLM.
        
        Args:
            prompt: Text prompt
            images: Optional list of base64-encoded images or file paths
            
        Returns:
            Generated text response
        """
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
        }
        
        if images:
            encoded_images = []
            for img in images:
                if Path(img).exists():
                    # It's a file path, read and encode
                    with open(img, "rb") as f:
                        encoded_images.append(base64.b64encode(f.read()).decode("utf-8"))
                else:
                    # Assume it's already base64 encoded
                    encoded_images.append(img)
            payload["images"] = encoded_images

        response = self.client.post(
            f"{self.base_url}/api/generate",
            json=payload,
        )
        response.raise_for_status()
        return response.json().get("response", "")

    def chat(self, messages: list[dict], images: list[str] | None = None) -> str:
        """
        Chat completion with message history.
        
        Args:
            messages: List of message dicts with 'role' and 'content'
            images: Optional images for the last message
            
        Returns:
            Assistant's response
        """
        if images and messages:
            # Add images to the last user message
            encoded_images = []
            for img in images:
                if Path(img).exists():
                    with open(img, "rb") as f:
                        encoded_images.append(base64.b64encode(f.read()).decode("utf-8"))
                else:
                    encoded_images.append(img)
            messages[-1]["images"] = encoded_images

        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }

        response = self.client.post(
            f"{self.base_url}/api/chat",
            json=payload,
        )
        response.raise_for_status()
        return response.json().get("message", {}).get("content", "")

    def is_available(self) -> bool:
        """Check if Ollama server is available."""
        try:
            response = self.client.get(f"{self.base_url}/api/tags")
            return response.status_code == 200
        except Exception:
            return False

    def list_models(self) -> list[str]:
        """List available models."""
        try:
            response = self.client.get(f"{self.base_url}/api/tags")
            response.raise_for_status()
            models = response.json().get("models", [])
            return [m["name"] for m in models]
        except Exception:
            return []
