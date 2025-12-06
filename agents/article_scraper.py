"""
Article Scraper Agent - Extracts full articles from news sites using saved selectors.
"""

import json
import re
from urllib.parse import urljoin
from agents.base_agent import BaseAgent
from utils.storage import Storage


class ArticleScraperAgent(BaseAgent):
    """Agent that extracts full articles from news sites."""

    # Models known to support vision
    VISION_MODELS = [
        "llama3.2-vision", "llava", "llava-llama3", "llava-phi3",
        "moondream", "bakllava", "cogvlm", "minicpm-v",
    ]

    def __init__(
        self,
        ollama_model: str = "llama3.2-vision",
        ollama_url: str = "http://localhost:11434",
        headless: bool = False,
        use_vision: bool = True,
        timeout: int = 60000,
        mongo_uri: str = "mongodb://localhost:27017",
        mongo_db: str = "PARL",
    ):
        super().__init__(ollama_model, ollama_url, headless, timeout)
        
        # Auto-detect if model supports vision
        model_lower = ollama_model.lower()
        is_vision_model = any(v in model_lower for v in self.VISION_MODELS)
        
        if use_vision and not is_vision_model:
            print(f"⚠️ Model '{ollama_model}' is text-only, disabling vision mode")
            self.use_vision = False
        else:
            self.use_vision = use_vision
            
        self.storage = Storage(uri=mongo_uri, database=mongo_db)

    def get_article_links(self, news_url: str, selectors: dict) -> list[str]:
        """
        Get all article links from a news page using saved selectors.
        
        Args:
            news_url: URL of the news listing page
            selectors: Saved selectors dict with 'card' and 'link' keys
            
        Returns:
            List of absolute article URLs
        """
        self.navigate(news_url)
        
        card_selector = selectors.get("card", "")
        link_selector = selectors.get("link", "a")
        
        if not card_selector:
            return []
        
        links = []
        try:
            cards = self.page.locator(card_selector).all()
            
            for card in cards:
                try:
                    link_el = card.locator(link_selector).first
                    href = link_el.get_attribute("href")
                    
                    if href:
                        # Make absolute URL
                        absolute_url = urljoin(news_url, href)
                        
                        # Skip non-article links
                        if self._is_article_url(absolute_url):
                            links.append(absolute_url)
                except Exception:
                    continue
                    
        except Exception as e:
            print(f"⚠️ Error getting links: {e}")
        
        # Remove duplicates while preserving order
        seen = set()
        unique_links = []
        for link in links:
            if link not in seen:
                seen.add(link)
                unique_links.append(link)
        
        return unique_links

    def _is_article_url(self, url: str) -> bool:
        """Check if URL looks like an article (not category/tag/etc)."""
        # Skip common non-article patterns
        skip_patterns = [
            '/category/', '/tag/', '/author/', '/page/',
            '/search', '/login', '/register', '/contact',
            '/about', '/privacy', '/terms', '/feed',
            '#', 'javascript:', 'mailto:'
        ]
        url_lower = url.lower()
        return not any(pattern in url_lower for pattern in skip_patterns)

    def extract_article(self, url: str) -> dict | None:
        """
        Extract article content from a URL.
        
        Args:
            url: Article URL
            
        Returns:
            Article dict with title, authors, date, content, etc.
        """
        try:
            self.navigate(url, wait_after=2.0)
        except Exception as e:
            print(f"   ⚠️ Failed to load: {e}")
            return None
        
        # First try to extract using common HTML patterns
        article_data = self._extract_from_html()
        
        # If we didn't get enough data, use LLM
        if not article_data.get("title") or not article_data.get("maintext"):
            llm_data = self._extract_with_llm()
            # Merge LLM data with HTML data (HTML takes precedence)
            for key, value in llm_data.items():
                if not article_data.get(key):
                    article_data[key] = value
        
        # Set URL
        article_data["url"] = url
        
        # Detect language if not found
        if not article_data.get("language"):
            article_data["language"] = self._detect_language()
        
        return article_data

    def _extract_from_html(self) -> dict:
        """Extract article data using common HTML patterns."""
        return self.page.evaluate("""
            () => {
                const data = {
                    title: '',
                    authors: '',
                    publish_date: '',
                    main_image: '',
                    maintext: '',
                    language: ''
                };
                
                // Title - try multiple selectors
                const titleSelectors = [
                    'h1.title', 'h1.article-title', 'h1.post-title', 'h1.entry-title',
                    'article h1', '.article h1', '.post h1', '.content h1',
                    '[itemprop="headline"]', 'meta[property="og:title"]',
                    'h1'
                ];
                for (const sel of titleSelectors) {
                    const el = document.querySelector(sel);
                    if (el) {
                        data.title = el.content || el.innerText?.trim();
                        if (data.title) break;
                    }
                }
                
                // Authors
                const authorSelectors = [
                    '[itemprop="author"]', '[rel="author"]', '.author', '.byline',
                    '.article-author', '.post-author', 'meta[name="author"]',
                    '[class*="author"]', 'a[href*="/author/"]'
                ];
                for (const sel of authorSelectors) {
                    const el = document.querySelector(sel);
                    if (el) {
                        data.authors = el.content || el.innerText?.trim();
                        if (data.authors) break;
                    }
                }
                
                // Publish date
                const dateSelectors = [
                    'time[datetime]', '[itemprop="datePublished"]',
                    'meta[property="article:published_time"]',
                    '.date', '.publish-date', '.post-date', '.article-date',
                    '[class*="date"]', '[class*="time"]'
                ];
                for (const sel of dateSelectors) {
                    const el = document.querySelector(sel);
                    if (el) {
                        data.publish_date = el.getAttribute('datetime') || 
                                           el.content || 
                                           el.innerText?.trim();
                        if (data.publish_date) break;
                    }
                }
                
                // Main image
                const imageSelectors = [
                    'meta[property="og:image"]', '[itemprop="image"]',
                    'article img', '.article img', '.post img',
                    '.featured-image img', '.article-image img',
                    'figure img', '.content img'
                ];
                for (const sel of imageSelectors) {
                    const el = document.querySelector(sel);
                    if (el) {
                        data.main_image = el.content || el.src || el.getAttribute('data-src');
                        if (data.main_image) break;
                    }
                }
                
                // Main text - try to get article body
                const contentSelectors = [
                    'article .content', 'article .body', 'article .text',
                    '.article-content', '.article-body', '.post-content', '.post-body',
                    '.entry-content', '[itemprop="articleBody"]',
                    'article p', '.article p', 'main p'
                ];
                for (const sel of contentSelectors) {
                    const els = document.querySelectorAll(sel);
                    if (els.length > 0) {
                        // If selector ends with 'p', get all paragraphs
                        if (sel.endsWith(' p') || sel === 'article p') {
                            const paragraphs = Array.from(els).map(p => p.innerText?.trim()).filter(t => t && t.length > 50);
                            data.maintext = paragraphs.join('\\n\\n');
                        } else {
                            data.maintext = els[0].innerText?.trim();
                        }
                        if (data.maintext && data.maintext.length > 200) break;
                    }
                }
                
                // Language
                data.language = document.documentElement.lang || 
                               document.querySelector('meta[http-equiv="content-language"]')?.content ||
                               '';
                
                return data;
            }
        """)

    def _extract_with_llm(self) -> dict:
        """Use LLM to extract article data from page content."""
        # Get page text content
        text_content = self.page.evaluate("""
            () => {
                const article = document.querySelector('article, main, .article, .post, .content') || document.body;
                return article.innerText?.substring(0, 8000) || '';
            }
        """)
        
        prompt = f"""Extract article information from this text.

TEXT:
{text_content[:6000]}

Return JSON only:
{{
    "title": "<article headline>",
    "authors": "<author name(s) or empty>",
    "publish_date": "<date in YYYY-MM-DD format or as found>",
    "maintext": "<main article text, first 500 words>"
}}"""

        response = self.ollama.generate(prompt)
        
        try:
            cleaned = re.sub(r'```json?\s*|```', '', response.strip())
            match = re.search(r'\{[\s\S]*\}', cleaned)
            if match:
                return json.loads(match.group())
        except Exception:
            pass
        
        return {}

    def _detect_language(self) -> str:
        """Detect page language."""
        lang = self.page.evaluate("""
            () => {
                return document.documentElement.lang || 
                       document.querySelector('html')?.getAttribute('lang') ||
                       document.querySelector('meta[http-equiv="content-language"]')?.content ||
                       'en';
            }
        """)
        return lang.split('-')[0] if lang else 'en'

    def run(self, site_url: str = None, limit: int = 10, skip_existing: bool = True) -> dict:
        """
        Extract articles from a site using saved selectors.
        
        Args:
            site_url: Specific site URL to process, or None for all sites
            limit: Maximum number of articles to extract per site
            skip_existing: Skip articles that already exist in database
            
        Returns:
            Result dict with extracted articles count
        """
        result = {
            "success": False,
            "sites_processed": 0,
            "articles_extracted": 0,
            "articles_skipped": 0,
            "errors": [],
        }

        # Get saved structures
        if site_url:
            structures = [self.storage.get_structure_by_site(site_url)]
            structures = [s for s in structures if s]  # Filter None
        else:
            structures = self.storage.get_all_structures()
        
        if not structures:
            result["errors"].append("No saved news structures found")
            return result

        print(f"📚 Found {len(structures)} site(s) to process")

        for structure in structures:
            site = structure.get("site_url", "Unknown")
            news_url = structure.get("news_url", "")
            selectors = structure.get("selectors", {})
            
            print(f"\n{'='*60}")
            print(f"🌐 Site: {site}")
            print(f"   News URL: {news_url}")
            print("="*60)
            
            if not news_url or not selectors:
                print("   ⚠️ Missing news URL or selectors, skipping...")
                continue
            
            # Get article links
            print(f"\n🔗 Getting article links...")
            article_urls = self.get_article_links(news_url, selectors)
            print(f"   Found {len(article_urls)} article links")
            
            if not article_urls:
                continue
            
            # Limit articles
            article_urls = article_urls[:limit]
            
            # Extract each article
            extracted = 0
            for i, url in enumerate(article_urls, 1):
                print(f"\n[{i}/{len(article_urls)}] {url[:60]}...")
                
                # Skip if exists
                if skip_existing and self.storage.article_exists(url):
                    print(f"   ⏭️ Already exists, skipping...")
                    result["articles_skipped"] += 1
                    continue
                
                # Extract article
                article = self.extract_article(url)
                
                if article and article.get("title"):
                    # Save to MongoDB
                    self.storage.save_article(article)
                    extracted += 1
                    result["articles_extracted"] += 1
                    print(f"   ✅ {article['title'][:50]}...")
                else:
                    print(f"   ❌ Failed to extract")
                    result["errors"].append(f"Failed: {url}")
            
            result["sites_processed"] += 1
            print(f"\n📊 Extracted {extracted} articles from {site}")

        result["success"] = result["articles_extracted"] > 0
        return result

    def stop_browser(self):
        """Clean up resources."""
        super().stop_browser()
        self.storage.close()
