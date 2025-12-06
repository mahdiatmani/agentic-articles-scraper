"""
CSV loader for reading website lists.
"""

import csv
from pathlib import Path


def load_sites_from_csv(csv_path: str) -> list[str]:
    """
    Load website URLs from a CSV file.
    
    The CSV should have a 'url' column, or URLs in the first column.
    
    Args:
        csv_path: Path to the CSV file
        
    Returns:
        List of URLs
    """
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")
    
    urls = []
    
    with open(path, "r", encoding="utf-8") as f:
        # Try to detect if it has headers
        sample = f.read(1024)
        f.seek(0)
        
        has_header = csv.Sniffer().has_header(sample)
        reader = csv.reader(f)
        
        if has_header:
            headers = next(reader)
            # Find the URL column
            url_col = 0
            for i, h in enumerate(headers):
                if h.lower() in ("url", "website", "site", "link", "domain"):
                    url_col = i
                    break
            
            for row in reader:
                if row and len(row) > url_col:
                    url = row[url_col].strip()
                    if url and not url.startswith("#"):
                        urls.append(normalize_url(url))
        else:
            for row in reader:
                if row:
                    url = row[0].strip()
                    if url and not url.startswith("#"):
                        urls.append(normalize_url(url))
    
    return urls


def normalize_url(url: str) -> str:
    """Ensure URL has a scheme."""
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url
