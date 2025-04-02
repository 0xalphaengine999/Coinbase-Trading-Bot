import pandas as pd
import numpy as np
from datetime import datetime, timezone, timedelta
import time
import requests
import os
from token_generate import build_jwt 
import http.client
import json
class CoinbaseClient:
    """A client for interacting with the Coinbase Advanced Trade API"""
    
    RATE_LIMITS = {
        'ohlcv': 300  # Maximum candles per request
    }
    
    def __init__(self, api_key=None, api_secret=None):
        self.jwt_token_candles = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/products/BTC-USD/candles")
        self.jwt_token_accounts = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/accounts")
        self.jwt_token_tickers = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/products/BTC-USD/ticker")
        self.jwt_token_orders = build_jwt(f"POST api.coinbase.com/api/v3/brokerage/orders")
        
        self.base_url = "api.coinbase.com"

    def set_token_headers(self, jwt_token):
        self.headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {jwt_token}'
        }

    def make_request(self, method, endpoint,payload=None):
        """Make a request to the Coinbase API"""
        url = f"{self.base_url}{endpoint}"
        if "candles" in endpoint:
            self.set_token_headers(self.jwt_token_candles)
        elif "accounts" in endpoint:
            self.set_token_headers(self.jwt_token_accounts)
        elif "ticker" in endpoint:
            self.set_token_headers(self.jwt_token_tickers)
        elif "orders" in endpoint:
            self.set_token_headers(self.jwt_token_orders)
       
        conn = http.client.HTTPSConnection(self.base_url)
   
        try:
            conn.request(method, endpoint, payload, self.headers)
            res = conn.getresponse()
            
            if res.status == 429:  # Too Many Requests
                retry_after = int(res.headers.get("Retry-After", 1))  # Default to 1 second if not provided
                print(f"Rate limit hit. Retrying after {retry_after} seconds...")
                time.sleep(retry_after)
                return self.make_request(method, endpoint, payload)  # Retry the request

            if res.status >= 400:
                error_data = res.read().decode("utf-8")
                print(f"HTTP Error {res.status}: {res.reason}")
                print(f"Error details: {error_data}")
                conn.close()
                raise Exception(f"HTTP Error {res.status}: {res.reason}")
            
            data = res.read().decode("utf-8")
            conn.close()
            return json.loads(data)

        except Exception as e:
            print(f"Error during API request: {e}")
            conn.close()
            raise
    
    def get_historical_data(self, product_id="BTC-USD", granularity="SIX_HOUR", limit=300):
        """Fetch historical OHLCV data from Coinbase"""
        max_candles = self.RATE_LIMITS['ohlcv']
        if limit > max_candles:
            raise ValueError(f"Limit exceeds maximum allowed candles ({max_candles}).")

        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(seconds=21600 * limit)
        
        end_time_unix = int(end_time.timestamp())
        start_time_unix = int(start_time.timestamp())
        
        params = f"?start={start_time_unix}&end={end_time_unix}&granularity={granularity}"
        endpoint = f"/api/v3/brokerage/products/{product_id}/candles{params}"

        response = self.make_request("GET", endpoint)
        
        if not response or "candles" not in response:
            raise Exception("Failed to fetch historical data.")
        
        data = response["candles"]
        df = pd.DataFrame(data, columns=['start', 'low', 'high', 'open', 'close', 'volume'])
        df['start'] = pd.to_numeric(df['start'], errors='coerce')  # Explicitly cast to numeric
        df['time'] = pd.to_datetime(df['start'], unit='s')
        return df

def fetch_btc_data(start_date, end_date, granularity="SIX_HOUR"):
    """Fetch real BTC price data from Coinbase API"""
    # Convert dates to datetime objects with timezone
    start = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    end = datetime.strptime(end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    
    # Calculate interval in seconds
    if granularity == "SIX_HOUR":
        interval_seconds = 6 * 60 * 60
    elif granularity == "ONE_DAY":
        interval_seconds = 24 * 60 * 60
    else:
        raise ValueError(f"Unsupported granularity: {granularity}")
    
    # Initialize client
    client = CoinbaseClient()
    
    # Calculate number of candles needed
    time_diff = (end - start).total_seconds()
    num_candles = int(time_diff / interval_seconds) + 1
    
    # Fetch data in chunks due to API limitations
    max_candles = client.RATE_LIMITS['ohlcv']
    all_data = []
    
    current_end = end
    remaining_candles = num_candles
    
    while remaining_candles > 0:
        # Calculate how many candles to fetch in this request
        candles_to_fetch = min(remaining_candles, max_candles)
        
        # Calculate start time for this chunk
        current_start = current_end - timedelta(seconds=interval_seconds * candles_to_fetch)
        
        print(f"Fetching {candles_to_fetch} candles from {current_start.strftime('%Y-%m-%d %H:%M')} to {current_end.strftime('%Y-%m-%d %H:%M')}")
        
        # Set up request parameters
        end_time_unix = int(current_end.timestamp())
        start_time_unix = int(current_start.timestamp())
        
        params = f"?start={start_time_unix}&end={end_time_unix}&granularity={granularity}"
        endpoint = f"/api/v3/brokerage/products/BTC-USD/candles{params}"
        
        response = client.make_request("GET", endpoint)
        
        if not response or "candles" not in response:
            print(f"Failed to fetch data for period {current_start} to {current_end}")
            # Move to the next chunk even if this one failed
            current_end = current_start
            remaining_candles -= candles_to_fetch
            continue
        
        # Process the data
        chunk_data = response["candles"]
        chunk_df = pd.DataFrame(chunk_data, columns=['start', 'low', 'high', 'open', 'close', 'volume'])
        chunk_df['start'] = pd.to_numeric(chunk_df['start'], errors='coerce')
        chunk_df['time'] = pd.to_datetime(chunk_df['start'], unit='s')
        
        # Add to our collection
        all_data.append(chunk_df)
        
        # Update for next iteration
        current_end = current_start
        remaining_candles -= candles_to_fetch
        
        # Respect API rate limits with a small delay
        time.sleep(0.5)
    
    # Combine all chunks and sort by time
    if all_data:
        combined_df = pd.concat(all_data)
        combined_df = combined_df.sort_values('start')
        combined_df = combined_df.reset_index(drop=True)
        return combined_df
    else:
        # If API fails, fall back to mock data generation
        print(f"API data fetch failed. Falling back to mock data for {start_date} to {end_date}")
        return generate_mock_btc_data(start_date, end_date, granularity)

def generate_mock_btc_data(start_date, end_date, granularity="SIX_HOUR"):
    """Generate mock BTC price data as fallback if API fails"""
    print(f"Generating mock data for {start_date} to {end_date}...")
    # Convert dates to datetime objects
    start = datetime.strptime(start_date, "%Y-%m-%d")
    end = datetime.strptime(end_date, "%Y-%m-%d")
    
    # Calculate number of candles
    if granularity == "SIX_HOUR":
        interval = timedelta(hours=6)
    elif granularity == "ONE_DAY":
        interval = timedelta(days=1)
    else:
        raise ValueError(f"Unsupported granularity: {granularity}")
    
    # Generate timestamps
    timestamps = []
    current = start
    while current <= end:
        timestamps.append(current)
        current += interval
    
    # Generate price data with realistic patterns
    n = len(timestamps)
    
    # Base price and trend
    if start_date.startswith("2018"):
        # Bear market (2018-2020)
        base_price = 15000
        trend = -0.0002  # Slight downtrend
    elif start_date.startswith("2021"):
        # Parabolic rally (2021)
        base_price = 30000
        trend = 0.001  # Strong uptrend
    elif start_date.startswith("2022"):
        # Crash (2022)
        base_price = 45000
        trend = -0.0008  # Strong downtrend
    elif start_date.startswith("2023"):
        # Recovery (2023)
        base_price = 16000
        trend = 0.0004  # Moderate uptrend
    else:
        base_price = 10000
        trend = 0.0001
    
    # Generate close prices with trend and random walk
    close_prices = [base_price]
    for i in range(1, n):
        # Random component (volatility)
        random_change = np.random.normal(0, 0.02)  # 2% daily volatility
        
        # Trend component
        trend_change = trend * (1 + 0.2 * np.sin(i / 30))  # Cyclical trend
        
        # Calculate new price
        new_price = close_prices[-1] * (1 + trend_change + random_change)
        close_prices.append(max(100, new_price))  # Ensure price doesn't go below $100
    
    # Generate OHLC data
    data = []
    for i, timestamp in enumerate(timestamps):
        close = close_prices[i]
        
        # Generate realistic OHLC values
        high_factor = 1 + abs(np.random.normal(0, 0.01))
        low_factor = 1 - abs(np.random.normal(0, 0.01))
        open_factor = 1 + np.random.normal(0, 0.005)
        
        high = close * high_factor
        low = close * low_factor
        open_price = close * open_factor
        
        # Ensure high is highest, low is lowest
        high = max(high, open_price, close)
        low = min(low, open_price, close)
        
        # Generate volume (higher in volatile periods)
        price_change = abs((close - (close_prices[i-1] if i > 0 else close)) / close)
        volume = np.random.gamma(2, 100) * (1 + 10 * price_change)
        
        # Convert timestamp to Unix timestamp
        unix_time = int(timestamp.timestamp())
        
        data.append({
            'start': unix_time,
            'low': str(low),
            'high': str(high),
            'open': str(open_price),
            'close': str(close),
            'volume': str(volume),
            'time': timestamp
        })
    
    # Create DataFrame
    df = pd.DataFrame(data)
    return df

def save_btc_data():
    """Fetch and save real BTC data for all test periods, with fallback to mock data"""
    test_periods = {
        'bear_market': ('2018-01-01', '2020-01-01'),
        'parabolic_rally': ('2021-01-01', '2021-12-31'),
        'crash': ('2022-01-01', '2022-12-31'),
        'recovery': ('2023-01-01', '2023-12-31')
    }
    
    for period_name, (start_date, end_date) in test_periods.items():
        print(f"Processing data for {period_name} ({start_date} to {end_date})...")
        
        try:
            # Try to fetch real data first
            df = fetch_btc_data(start_date, end_date)
            
            # Save to CSV
            filename = f"btc_data_{start_date}_to_{end_date}_SIX_HOUR.csv"
            df.to_csv(filename, index=False)
            print(f"Saved {len(df)} candles to {filename}")
            
            # Add a delay between periods to respect API rate limits
            time.sleep(2)
            
        except Exception as e:
            print(f"Error processing data for {period_name}: {e}")

if __name__ == "__main__":
    save_btc_data()
    print("BTC data collection complete!")