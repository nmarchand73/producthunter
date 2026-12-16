"""
ProductHunt scraper module.

Handles web scraping of ProductHunt daily products with respectful rate limiting.
"""

import time
import logging
import requests
from bs4 import BeautifulSoup
from typing import List, Dict, Optional
from datetime import datetime
import urllib3

# Disable SSL warnings for corporate networks
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logger = logging.getLogger(__name__)


class ProductHuntScraper:
    """Scraper for ProductHunt daily products."""
    
    def __init__(self, delay: float = 1.0, max_retries: int = 3):
        """Initialize the scraper with rate limiting settings.
        
        Args:
            delay: Delay between requests in seconds
            max_retries: Maximum number of retries for failed requests
        """
        self.delay = delay
        self.max_retries = max_retries
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'ProductHunt Daily Recap CLI Tool v1.0',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        })
        # Handle SSL issues in corporate environments
        self.session.verify = False
    
    def scrape_daily_products(self, date: str = None) -> List[Dict]:
        """Scrape products for a specific date.
        
        Args:
            date: Date in YYYY-MM-DD format. If None, uses today.
            
        Returns:
            List of product dictionaries
        """
        if date is None:
            date = datetime.now().strftime('%Y-%m-%d')
        
        logger.info(f"Scraping ProductHunt for date: {date}")
        
        # For today's date, use the main page
        if date == datetime.now().strftime('%Y-%m-%d'):
            url = "https://www.producthunt.com/"
        else:
            # For historical dates, use time-travel URL
            url = f"https://www.producthunt.com/time-travel/{date}"
        
        try:
            products = self._fetch_products_from_url(url)
            logger.info(f"Successfully scraped {len(products)} products for {date}")
            return products
            
        except Exception as e:
            logger.error(f"Failed to scrape products for {date}: {str(e)}")
            # Return empty list instead of raising to allow graceful continuation
            return []
    
    def _fetch_products_from_url(self, url: str) -> List[Dict]:
        """Fetch and parse products from a URL.
        
        Args:
            url: ProductHunt URL to scrape
            
        Returns:
            List of parsed product data
        """
        for attempt in range(self.max_retries):
            try:
                logger.debug(f"Fetching URL: {url} (attempt {attempt + 1})")
                
                response = self.session.get(url, timeout=30)
                response.raise_for_status()
                
                # Parse HTML content
                soup = BeautifulSoup(response.content, 'html.parser')
                products = self._parse_products(soup)
                
                return products
                
            except requests.RequestException as e:
                logger.warning(f"Request failed (attempt {attempt + 1}): {str(e)}")
                if attempt < self.max_retries - 1:
                    time.sleep(self.delay * (2 ** attempt))  # Exponential backoff
                else:
                    raise
            
            finally:
                # Always respect rate limiting
                if attempt < self.max_retries - 1:
                    time.sleep(self.delay)
    
    def _parse_products(self, soup: BeautifulSoup) -> List[Dict]:
        """Parse products from BeautifulSoup object.
        
        Args:
            soup: BeautifulSoup parsed HTML
            
        Returns:
            List of product dictionaries
        """
        products = []
        
        try:
            # Look for product containers using common selectors
            # ProductHunt uses data-test attributes and specific CSS classes
            product_containers = soup.find_all(['div', 'article'], attrs={
                'data-test': lambda x: x and 'post-item' in x if x else False
            })
            
            if not product_containers:
                # Fallback: Look for common product card patterns
                product_containers = soup.find_all('div', class_=lambda x: x and any(
                    term in x.lower() for term in ['product', 'post', 'item'] if x
                ))
            
            logger.info(f"Found {len(product_containers)} potential product containers")
            
            for i, container in enumerate(product_containers[:20]):  # Limit to 20 products max
                try:
                    product = self._extract_product_data(container, i)
                    if product and product.get('name') and not product['name'].startswith('Product '):
                        # Only add if we got valid, non-generic data
                        products.append(product)
                except Exception as e:
                    logger.warning(f"Failed to parse product {i}: {str(e)}")
                    continue
            
            if not products:
                logger.warning("No meaningful products extracted from the page")

        except Exception as e:
            logger.error(f"Error parsing products: {str(e)}")
            products = []

        return products
    
    def _extract_product_data(self, container, index: int) -> Dict:
        """Extract product data from a container element.
        
        Args:
            container: BeautifulSoup element containing product data
            index: Product index for fallback naming
            
        Returns:
            Dictionary with product data
        """
        product = {}
        
        # Extract product name
        name_selectors = [
            'h3', 'h2', '[data-test*="name"]', '.name', '.title',
            'a[href*="/posts/"]', '[class*="name"]', '[class*="title"]'
        ]
        
        name = self._find_text_by_selectors(container, name_selectors)
        product['name'] = name or f"Product {index + 1}"
        
        # Extract tagline/description
        tagline_selectors = [
            '.tagline', '.description', '[data-test*="tagline"]',
            'p', '.subtitle', '[class*="tagline"]', '[class*="description"]'
        ]
        
        tagline = self._find_text_by_selectors(container, tagline_selectors)
        product['tagline'] = tagline or "No description available"
        
        # Extract votes (look for numbers)
        votes_selectors = [
            '[data-test*="vote"]', '.votes', '.vote-count', '.upvote',
            '[class*="vote"]', '[class*="count"]'
        ]
        
        votes_text = self._find_text_by_selectors(container, votes_selectors)
        votes = self._extract_number(votes_text) if votes_text else 0
        product['votes'] = votes
        
        # Extract comments count
        comments_selectors = [
            '[data-test*="comment"]', '.comments', '.comment-count',
            '[class*="comment"]', '[href*="comments"]'
        ]
        
        comments_text = self._find_text_by_selectors(container, comments_selectors)
        comments = self._extract_number(comments_text) if comments_text else 0
        product['comments'] = comments
        
        # Extract product URL
        url_element = container.find('a', href=lambda x: x and '/posts/' in x if x else False)
        if url_element and url_element.get('href'):
            href = url_element['href']
            product['url'] = href if href.startswith('http') else f"https://www.producthunt.com{href}"
        else:
            product['url'] = f"https://www.producthunt.com/posts/product-{index + 1}"
        
        # Extract maker name
        maker_selectors = [
            '[data-test*="maker"]', '.maker', '.author', '.creator',
            '[class*="maker"]', '[class*="author"]'
        ]
        
        maker = self._find_text_by_selectors(container, maker_selectors)
        product['maker'] = maker or "Unknown Maker"
        
        # Extract category (often harder to find)
        category_selectors = [
            '.category', '.tag', '[data-test*="category"]',
            '[class*="category"]', '[class*="tag"]'
        ]
        
        category = self._find_text_by_selectors(container, category_selectors)
        product['category'] = category or "General"
        
        # Add timestamp
        product['launched_at'] = datetime.now().isoformat()
        
        return product
    
    def _find_text_by_selectors(self, container, selectors: List[str]) -> Optional[str]:
        """Find text content using multiple CSS selectors.
        
        Args:
            container: BeautifulSoup element to search in
            selectors: List of CSS selectors to try
            
        Returns:
            First matching text content or None
        """
        for selector in selectors:
            try:
                element = container.select_one(selector)
                if element and element.get_text(strip=True):
                    return element.get_text(strip=True)
            except Exception:
                continue
        return None
    
    def _extract_number(self, text: str) -> int:
        """Extract the first number from a text string.
        
        Args:
            text: Text that may contain numbers
            
        Returns:
            First number found or 0
        """
        if not text:
            return 0
            
        import re
        numbers = re.findall(r'\d+', text.replace(',', ''))
        return int(numbers[0]) if numbers else 0
