"""
MongoDB storage for scraped data.
"""

from datetime import datetime
from pymongo import MongoClient
from pymongo.database import Database
from pymongo.collection import Collection


class Storage:
    """MongoDB storage for scraper agents."""

    def __init__(
        self,
        uri: str = "mongodb://localhost:27017",
        database: str = "PARL",
    ):
        """
        Initialize MongoDB storage.
        
        Args:
            uri: MongoDB connection URI
            database: Database name (default: PARL)
        """
        self.uri = uri
        self.database_name = database
        self._client: MongoClient | None = None
        self._db: Database | None = None

    def connect(self) -> Database:
        """Connect to MongoDB."""
        if self._client is None:
            self._client = MongoClient(self.uri, serverSelectionTimeoutMS=5000)
            # Test connection
            self._client.admin.command('ping')
            self._db = self._client[self.database_name]
        return self._db

    @property
    def db(self) -> Database:
        """Get database, connecting if needed."""
        if self._db is None:
            self.connect()
        return self._db

    @property
    def sites(self) -> Collection:
        """Get sites collection."""
        return self.db["sites"]

    @property
    def structures(self) -> Collection:
        """Get news_structures collection."""
        return self.db["news_structures"]

    @property
    def articles(self) -> Collection:
        """Get articles collection."""
        return self.db["articles"]

    def is_available(self) -> bool:
        """Check if MongoDB is available."""
        try:
            self.connect()
            return True
        except Exception:
            return False

    def site_exists(self, site_url: str) -> bool:
        """Check if a site already exists in the database."""
        return self.structures.find_one({"site_url": site_url}) is not None

    def save_site(self, source_url: str, news_url: str, reason: str = "") -> str:
        """Save or update a site's news section URL."""
        doc = {
            "source_url": source_url,
            "news_url": news_url,
            "reason": reason,
            "scraped_at": datetime.utcnow(),
        }
        # Update if exists, insert if not
        result = self.sites.update_one(
            {"source_url": source_url},
            {"$set": doc},
            upsert=True
        )
        return str(result.upserted_id) if result.upserted_id else "updated"

    def save_news_structure(
        self,
        site_url: str,
        news_url: str,
        card_selector: str,
        title_selector: str,
        link_selector: str,
        description_selector: str = "",
        image_selector: str = "",
        date_selector: str = "",
        category_selector: str = "",
        sample_cards: list[dict] = None,
    ) -> str:
        """
        Save the news card structure for a site.
        
        Args:
            site_url: Original site URL
            news_url: News section URL
            card_selector: CSS selector for news card container
            title_selector: CSS selector for title within card
            link_selector: CSS selector for link within card
            description_selector: CSS selector for description (optional)
            image_selector: CSS selector for image (optional)
            date_selector: CSS selector for date (optional)
            category_selector: CSS selector for category/tag (optional)
            sample_cards: Sample extracted cards for verification
            
        Returns:
            Inserted/updated document ID as string
        """
        doc = {
            "site_url": site_url,
            "news_url": news_url,
            "selectors": {
                "card": card_selector,
                "title": title_selector,
                "link": link_selector,
                "description": description_selector,
                "image": image_selector,
                "date": date_selector,
                "category": category_selector,
            },
            "sample_cards": sample_cards or [],
            "scraped_at": datetime.utcnow(),
        }
        # Update if exists, insert if not (based on site_url)
        result = self.structures.update_one(
            {"site_url": site_url},
            {"$set": doc},
            upsert=True
        )
        return str(result.upserted_id) if result.upserted_id else "updated"

    def get_all_sites(self) -> list[dict]:
        """Get all saved sites."""
        return list(self.sites.find())

    def get_all_structures(self) -> list[dict]:
        """Get all saved news structures."""
        return list(self.structures.find())

    def get_structure_by_site(self, site_url: str) -> dict | None:
        """Get news structure for a specific site."""
        return self.structures.find_one({"site_url": site_url})

    def article_exists(self, url: str) -> bool:
        """Check if an article already exists in the database."""
        return self.articles.find_one({"url": url}) is not None

    def save_article(self, article: dict) -> str:
        """
        Save an article to the database.
        
        Args:
            article: Article dict with url, title, authors, etc.
            
        Returns:
            Inserted/updated document ID
        """
        article["scraped_at"] = datetime.utcnow()
        
        # Upsert based on URL
        result = self.articles.update_one(
            {"url": article.get("url")},
            {"$set": article},
            upsert=True
        )
        return str(result.upserted_id) if result.upserted_id else "updated"

    def get_all_articles(self, site_url: str = None, limit: int = 100) -> list[dict]:
        """Get articles, optionally filtered by source site."""
        query = {}
        if site_url:
            query["url"] = {"$regex": site_url.replace("https://", "").replace("http://", "").split("/")[0]}
        return list(self.articles.find(query).limit(limit))

    def get_articles_count(self) -> int:
        """Get total number of articles."""
        return self.articles.count_documents({})

    def clear_all(self):
        """Clear all data."""
        self.sites.delete_many({})
        self.structures.delete_many({})
        self.articles.delete_many({})

    def close(self):
        """Close the MongoDB connection."""
        if self._client:
            self._client.close()
            self._client = None
            self._db = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
