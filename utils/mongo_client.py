"""
MongoDB client for storing scraped data.
"""

from datetime import datetime
from typing import Any
from pymongo import MongoClient
from pymongo.database import Database
from pymongo.collection import Collection


class MongoStorage:
    """MongoDB storage for scraper agents."""

    def __init__(
        self,
        uri: str = "mongodb://localhost:27017",
        database: str = "scraper_agents",
    ):
        """
        Initialize MongoDB connection.
        
        Args:
            uri: MongoDB connection URI
            database: Database name to use
        """
        self.uri = uri
        self.database_name = database
        self._client: MongoClient | None = None
        self._db: Database | None = None

    def connect(self) -> Database:
        """Connect to MongoDB and return the database."""
        if self._client is None:
            self._client = MongoClient(self.uri, serverSelectionTimeoutMS=5000)
            # Test connection
            self._client.admin.command('ping')
            self._db = self._client[self.database_name]
        return self._db

    def close(self):
        """Close the MongoDB connection."""
        if self._client:
            self._client.close()
            self._client = None
            self._db = None

    @property
    def db(self) -> Database:
        """Get the database, connecting if needed."""
        if self._db is None:
            self.connect()
        return self._db

    def get_collection(self, name: str) -> Collection:
        """Get a collection by name."""
        return self.db[name]

    def is_available(self) -> bool:
        """Check if MongoDB is available."""
        try:
            self.connect()
            return True
        except Exception:
            return False

    def save_news_links(self, links: list[dict], source_url: str) -> list[str]:
        """
        Save news links to the 'news_links' collection.
        
        Args:
            links: List of link dicts with 'text', 'href', 'reason' etc.
            source_url: The URL where these links were found
            
        Returns:
            List of inserted document IDs as strings
        """
        collection = self.get_collection("news_links")
        
        documents = []
        for i, link in enumerate(links):
            doc = {
                "rank": i + 1,
                "text": link.get("text", ""),
                "href": link.get("href", ""),
                "reason": link.get("reason", ""),
                "source_url": source_url,
                "scraped_at": datetime.utcnow(),
            }
            documents.append(doc)
        
        if documents:
            result = collection.insert_many(documents)
            return [str(id) for id in result.inserted_ids]
        return []

    def get_recent_news(self, limit: int = 10) -> list[dict]:
        """Get the most recent news links."""
        collection = self.get_collection("news_links")
        cursor = collection.find().sort("scraped_at", -1).limit(limit)
        return list(cursor)

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
