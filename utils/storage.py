"""
TinyDB storage for scraped data.
Simple JSON-based local database - no server required.
"""

from datetime import datetime
from pathlib import Path
from tinydb import TinyDB, Query


class Storage:
    """TinyDB storage for scraper agents."""

    def __init__(self, db_path: str = "scraper_data.json"):
        """
        Initialize TinyDB storage.
        
        Args:
            db_path: Path to the JSON database file
        """
        self.db_path = Path(db_path)
        self.db = TinyDB(db_path)
        self.news_table = self.db.table("news_links")

    def save_news_links(self, links: list[dict], source_url: str) -> int:
        """
        Save news link to the database.
        
        Args:
            links: List with a single link dict
            source_url: The URL where the link was found
            
        Returns:
            Inserted document ID
        """
        link = links[0] if links else {}
        doc = {
            "text": link.get("text", ""),
            "news_url": link.get("href", ""),
            "reason": link.get("reason", ""),
            "source_url": source_url,
            "scraped_at": datetime.now().isoformat(),
        }
        return self.news_table.insert(doc)

    def get_recent_news(self, limit: int = 10) -> list[dict]:
        """Get the most recent news links."""
        all_docs = self.news_table.all()
        # Sort by scraped_at descending
        sorted_docs = sorted(all_docs, key=lambda x: x.get("scraped_at", ""), reverse=True)
        return sorted_docs[:limit]

    def get_by_source(self, source_url: str) -> list[dict]:
        """Get all news links from a specific source URL."""
        News = Query()
        return self.news_table.search(News.source_url == source_url)

    def clear_all(self):
        """Clear all data from the database."""
        self.db.truncate()

    def close(self):
        """Close the database."""
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
