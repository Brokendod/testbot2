from http.server import BaseHTTPRequestHandler
import json
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs

GAMMA_API_URL = "https://gamma-api.polymarket.com"

def fetch_json(url):
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json"
        })
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.loads(response.read().decode())
    except Exception as e:
        print(f"Error: {e}")
        return []

def parse_prices(market):
    try:
        prices = market.get('outcomePrices', '[]')
        if isinstance(prices, str):
            prices = json.loads(prices)
        if len(prices) >= 2:
            return float(prices[0] or 0), float(prices[1] or 0)
    except:
        pass
    return 0, 0

def days_until(date_str):
    if not date_str:
        return None
    for fmt in ["%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d"]:
        try:
            end = datetime.strptime(date_str, fmt).replace(tzinfo=timezone.utc)
            delta = end - datetime.now(timezone.utc)
            return max(0, delta.total_seconds() / 86400)
        except:
            continue
    return None

def scan_markets(min_profit=0.3):
    opportunities = []
    
    # Fetch events (multi-outcome)
    events = fetch_json(f"{GAMMA_API_URL}/events?limit=150&active=true&closed=false")
    
    for event in events:
        markets = [m for m in event.get('markets', []) if m.get('active') and not m.get('closed')]
        if len(markets) < 2:
            continue
        
        total_yes = 0
        details = []
        volume = 0
        
        for m in markets:
            yes, no = parse_prices(m)
            if yes == 0:
                yes = float(m.get('bestAsk') or m.get('lastTradePrice') or 0)
            total_yes += yes
            volume += float(m.get('volume') or 0)
            details.append({'q': m.get('question', '')[:50], 'yes': round(yes, 4)})
        
        if 0 < total_yes < 0.995:
            profit = (1 - total_yes) * 100
            if profit >= min_profit:
                days = days_until(event.get('endDate') or event.get('endDateIso'))
                ann = min(((1 + profit/100) ** (365/days) - 1) * 100, 9999) if days and days > 0 else None
                slug = event.get('slug', '')
                
                opportunities.append({
                    'title': event.get('title', 'N/A')[:80],
                    'url': f"https://polymarket.com/event/{slug}",
                    'type': 'multi',
                    'options': len(markets),
                    'total_yes': round(total_yes, 4),
                    'profit_pct': round(profit, 2),
                    'days': round(days, 1) if days else None,
                    'annualized': round(ann) if ann else None,
                    'volume': round(volume),
                    'details': details
                })
    
    # Fetch binary markets
    markets = fetch_json(f"{GAMMA_API_URL}/markets?limit=150&active=true&closed=false")
    
    for m in markets:
        if m.get('closed') or not m.get('active'):
            continue
        
        yes, no = parse_prices(m)
        if yes == 0:
            yes = float(m.get('bestAsk') or m.get('lastTradePrice') or 0)
        if no == 0:
            no = 1 - yes if yes > 0 else 0
        
        total = yes + no
        if 0 < total < 0.995:
            profit = (1 - total) * 100
            if profit >= min_profit:
                days = days_until(m.get('endDate') or m.get('endDateIso'))
                ann = min(((1 + profit/100) ** (365/days) - 1) * 100, 9999) if days and days > 0 else None
                slug = m.get('slug', '')
                
                opportunities.append({
                    'title': m.get('question', 'N/A')[:80],
                    'url': f"https://polymarket.com/event/{slug}",
                    'type': 'binary',
                    'options': 2,
                    'total_yes': round(yes, 4),
                    'profit_pct': round(profit, 2),
                    'days': round(days, 1) if days else None,
                    'annualized': round(ann) if ann else None,
                    'volume': round(float(m.get('volume') or 0))
                })
    
    # Dedupe and sort
    seen = set()
    unique = []
    for o in opportunities:
        key = o['title'][:30]
        if key not in seen:
            seen.add(key)
            unique.append(o)
    
    unique.sort(key=lambda x: x.get('annualized') or 0, reverse=True)
    
    return {
        'success': True,
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'count': len(unique),
        'opportunities': unique[:40]
    }


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        # Parse min_profit from query string
        min_profit = 0.3
        try:
            query = parse_qs(urlparse(self.path).query)
            if 'min_profit' in query:
                min_profit = float(query['min_profit'][0])
        except:
            pass
        
        # Run scan
        try:
            result = scan_markets(min_profit)
        except Exception as e:
            result = {'success': False, 'error': str(e)}
        
        # Send response
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())
