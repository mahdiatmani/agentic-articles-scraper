"""
Base agent class for all scraper agents.
"""

import time
from abc import ABC, abstractmethod
from playwright.sync_api import Page, Browser, Playwright, sync_playwright
from utils.ollama_client import OllamaClient


class BaseAgent(ABC):
    """Base class for all scraper agents."""
    
    def __init__(
        self,
        ollama_model: str = "llama3.2-vision",
        ollama_url: str = "http://localhost:11434",
        headless: bool = False,
        timeout: int = 60000,
    ):
        """
        Initialize the base agent.
        
        Args:
            ollama_model: Ollama model to use (vision model recommended)
            ollama_url: Ollama server URL
            headless: Run browser in headless mode
            timeout: Default timeout in milliseconds
        """
        self.ollama = OllamaClient(base_url=ollama_url, model=ollama_model)
        self.headless = headless
        self.timeout = timeout
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._page: Page | None = None

    def start_browser(self) -> Page:
        """Start the browser and return a page."""
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ]
        )
        self._page = self._browser.new_page(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
        )
        self._page.set_default_timeout(self.timeout)
        return self._page

    def navigate(self, url: str, wait_after: float = 2.0) -> None:
        """
        Navigate to a URL with smart waiting.
        
        Args:
            url: URL to navigate to
            wait_after: Additional seconds to wait after load (for JS rendering)
        """
        # Use 'commit' - just wait for response to start, most permissive
        # Then wait for the page to stabilize
        self.page.goto(url, wait_until="commit", timeout=self.timeout)
        
        # Give the page time to render
        time.sleep(wait_after)
        
        # Try to wait for DOM, but don't fail
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=10000)
        except Exception:
            pass

    def stop_browser(self):
        """Clean up browser resources."""
        if self._page:
            self._page.close()
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()

    @property
    def page(self) -> Page:
        """Get the current page, starting browser if needed."""
        if self._page is None:
            self.start_browser()
        return self._page

    def take_screenshot(self, path: str | None = None, quality: int = 50) -> str:
        """Take a compressed screenshot of the current page."""
        import tempfile
        if path is None:
            path = tempfile.gettempdir() + "/screenshot.jpg"
        
        # Take screenshot as JPEG with reduced quality for smaller file size
        self.page.screenshot(
            path=path,
            full_page=False,
            type="jpeg",
            quality=quality,
            scale="css",  # Use CSS pixels, not device pixels
        )
        return path

    def get_page_content(self) -> str:
        """Get the text content of the page."""
        return self.page.content()

    def get_clickable_elements(self) -> list[dict]:
        """
        Extract all clickable elements from the page.
        Returns a list of dicts with element info.
        """
        elements = self.page.evaluate("""
            () => {
                const clickables = document.querySelectorAll('a, button, [role="button"], [onclick], input[type="submit"]');
                return Array.from(clickables).map((el, index) => {
                    const rect = el.getBoundingClientRect();
                    return {
                        index: index,
                        tag: el.tagName.toLowerCase(),
                        text: el.innerText?.trim().substring(0, 100) || '',
                        href: el.href || '',
                        ariaLabel: el.getAttribute('aria-label') || '',
                        title: el.title || '',
                        visible: rect.width > 0 && rect.height > 0,
                        x: rect.x + rect.width / 2,
                        y: rect.y + rect.height / 2,
                    };
                }).filter(el => el.visible && (el.text || el.ariaLabel || el.title));
            }
        """)
        return elements

    @abstractmethod
    def run(self, url: str) -> dict:
        """
        Run the agent on a given URL.
        
        Args:
            url: URL to navigate to
            
        Returns:
            Result dict with agent-specific data
        """
        pass

    def __enter__(self):
        self.start_browser()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop_browser()
