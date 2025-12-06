"""
News Finder Agent - Uses LLM to find the News section/tab link.
"""

import json
import re
from agents.base_agent import BaseAgent
from utils.storage import Storage


class NewsFinderAgent(BaseAgent):
    """Agent that finds the News section link using LLM."""

    def __init__(
        self,
        ollama_model: str = "llama3.2-vision",
        ollama_url: str = "http://localhost:11434",
        headless: bool = False,
        use_vision: bool = True,
        timeout: int = 60000,
        db_path: str = "scraper_data.json",
    ):
        super().__init__(ollama_model, ollama_url, headless, timeout)
        self.use_vision = use_vision
        self.storage = Storage(db_path)

    def _find_news_section_with_vision(self) -> dict | None:
        """Use vision model to find the News section link."""
        screenshot_path = self.take_screenshot()
        elements = self.get_clickable_elements()
        
        links = [el for el in elements if el.get("href") and el["tag"] == "a"]
        
        elements_text = "\n".join([
            f"[{i}] {el['text'] or el['ariaLabel'] or el['title']} | URL: {el['href']}"
            for i, el in enumerate(links)
        ])

        prompt = f"""Look at this screenshot and find the MAIN NEWS SECTION link.

I'm looking for a navigation link like "News" that leads to the news section of the website.
NOT individual news articles - I want the main news category/section link.

Examples of what I want:
- "News" tab in the navigation menu
- Link to "/news" or "/news/" path
- Main news section link

LINKS:
{elements_text}

Return ONLY JSON:
{{"index": <number>, "reason": "<why this is the news section link>"}}

If not found, return:
{{"index": -1, "reason": "No news section link found"}}"""

        response = self.ollama.generate(prompt, images=[screenshot_path])
        return self._parse_llm_response(response, links)

    def _find_news_section_with_text(self) -> dict | None:
        """Use text-only analysis to find the News section link."""
        elements = self.get_clickable_elements()
        links = [el for el in elements if el.get("href") and el["tag"] == "a"]
        
        elements_text = "\n".join([
            f"[{i}] {el['text'] or el['ariaLabel'] or el['title']} | URL: {el['href']}"
            for i, el in enumerate(links)
        ])

        prompt = f"""Find the MAIN NEWS SECTION link from this list.

I'm looking for a navigation link like "News" that leads to the news section.
NOT individual news articles - I want the main news category/section link.

Look for:
- Links with text like "News", "Latest News", "Headlines"
- URLs containing "/news" path
- Navigation menu items for news

LINKS:
{elements_text}

Return ONLY JSON:
{{"index": <number>, "reason": "<why this is the news section link>"}}

If not found, return:
{{"index": -1, "reason": "No news section link found"}}"""

        response = self.ollama.generate(prompt)
        return self._parse_llm_response(response, links)

    def _parse_llm_response(self, response: str, links: list[dict]) -> dict | None:
        """Parse the LLM response and extract the news link."""
        try:
            cleaned = response.strip()
            if "```" in cleaned:
                cleaned = re.sub(r'```json?\s*', '', cleaned)
                cleaned = re.sub(r'```', '', cleaned)
            
            json_match = re.search(r'\{[^}]+\}', cleaned)
            if json_match:
                parsed = json.loads(json_match.group())
                idx = parsed.get("index", -1)
                
                if 0 <= idx < len(links):
                    return {
                        "text": links[idx].get("text") or links[idx].get("ariaLabel") or links[idx].get("title"),
                        "href": links[idx].get("href"),
                        "reason": parsed.get("reason", ""),
                    }
        except (json.JSONDecodeError, KeyError, IndexError) as e:
            print(f"⚠️ Failed to parse LLM response: {e}")
        
        return None

    def find_news_section(self) -> dict | None:
        """Find the news section link."""
        if self.use_vision:
            return self._find_news_section_with_vision()
        return self._find_news_section_with_text()

    def run(self, url: str, save: bool = True) -> dict:
        """
        Run the agent to find the news section link.
        
        Args:
            url: URL to navigate to
            save: Whether to save result to database
            
        Returns:
            Result dict with the news section URL
        """
        result = {
            "success": False,
            "url": url,
            "news_section": None,
            "error": None,
        }

        try:
            print(f"🌐 Navigating to {url}...")
            self.navigate(url)
            print(f"📄 Page loaded: {self.page.title()}")

            print(f"🔍 Looking for News section link...")
            news_link = self.find_news_section()
            
            if news_link:
                result["news_section"] = news_link
                result["success"] = True
                
                print(f"\n✅ Found News section:")
                print(f"   Text: {news_link['text']}")
                print(f"   URL: {news_link['href']}")
                print(f"   Reason: {news_link['reason']}")
                
                if save:
                    self.storage.save_news_links([news_link], url)
                    print(f"\n💾 Saved to database")
            else:
                result["error"] = "No news section link found"
                print("❌ Could not find news section link")

        except Exception as e:
            result["error"] = str(e)
            print(f"❌ Error: {e}")

        return result

    def stop_browser(self):
        """Clean up resources."""
        super().stop_browser()
        self.storage.close()

