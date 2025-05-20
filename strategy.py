import http.client
import json
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
from token_generate import build_jwt 
import time
import uuid

class CoinbaseBTCStrategy:
    def __init__(self):
        self.jwt_token_candles =""
        self.jwt_token_accounts = ""
        self.jwt_token_tickers =""
        self.jwt_token_orders = ""
        
        self.rebuild_jwt()
        self.base_url = "api.coinbase.com"
        self.set_token_headers(self.jwt_token_candles)
        self.portfolio_risk = 0.015  
        self.ema_window = (50, 200)
        self.rsi_period = 14

        self.FEES = {
            'tier1': {'volume': 10000, 'maker': 0.004, 'taker': 0.006},
            'tier2': {'volume': 50000, 'maker': 0.0035, 'taker': 0.005},
        }

        self.RATE_LIMITS = {
            'public': 10,     # Requests per second
            'private': 5,     # Requests per second
            'ohlcv': 300      # Max historical candles per call
        }
        self.last_request_time = None


    def rebuild_jwt(self):
        self.jwt_token_candles = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/products/BTC-GBP/candles")
        self.jwt_token_accounts = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/accounts")
        self.jwt_token_tickers = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/products/BTC-GBP/ticker")
        self.jwt_token_orders = build_jwt(f"POST api.coinbase.com/api/v3/brokerage/orders")

      

    def set_token_headers(self, jwt_token):
        self.headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {jwt_token}'
        }

    def calculate_fees(self, trade_volume, is_maker=True):
        fee_type = 'maker' if is_maker else 'taker'
        for tier in sorted(self.FEES.values(), key=lambda x: x['volume']):
            if trade_volume <= tier['volume']:
                return trade_volume * tier[fee_type]
            
        return trade_volume * self.FEES[max(self.FEES, key=lambda x: self.FEES[x]['volume'])][fee_type]
    

    def enforce_rate_limit(self, is_private=True):
        rate_limit = self.RATE_LIMITS['private'] if is_private else self.RATE_LIMITS['public']
        if self.last_request_time:
            elapsed_time = time.time() - self.last_request_time
            min_interval = 1 / rate_limit
            if elapsed_time < min_interval:
                time.sleep(min_interval - elapsed_time)
        self.last_request_time = time.time()
    
    
    def make_request(self, method, endpoint, payload=None):
        is_private = "brokerage" in endpoint  
        self.enforce_rate_limit(is_private)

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


    def trade_buy(self,amount):

        client_order_id = str(uuid.uuid4())  
        order_data = json.dumps({
            "side": "BUY",
            "product_id": "BTC-GBP",
            "order_configuration": {
                "market_market_ioc": {
                    "quote_size":  str(amount)
                }
            },
            "client_order_id": client_order_id
        })

        response = self.make_request("POST", "/api/v3/brokerage/orders", order_data)
        print(response)
        
    def trade_sell(self,amount):
        client_order_id = str(uuid.uuid4())  
        order_data = json.dumps({
            "side": "SELL",
            "product_id": "BTC-GBP",
            "order_configuration": {
                "market_market_ioc": {
                    "base_size": str(amount)  # Sell 0.001 BTC for GBP
                }
            },
            "client_order_id": client_order_id
        })

        response = self.make_request("POST", "/api/v3/brokerage/orders", order_data)
        print(response)

    def get_balance(self):
        accounts = self.make_request("GET", "/api/v3/brokerage/accounts")

        GBP_balance = next((acc['available_balance']['value'] for acc in accounts['accounts'] if acc['currency'] == "GBP"), 0)
        GBP_balance = float(GBP_balance)
       
        BTC_balance = next((acc['available_balance']['value'] for acc in accounts['accounts'] if acc['name'] == "BTC Wallet"), 0)
        BTC_balance = float(BTC_balance)    
        
        return (GBP_balance, BTC_balance)
    
    def get_btc_gbp_price(self):
        """Fetch the current BTC/GBP price."""
        try:
            # Make a request to the ticker endpoint
            ticker_data = self.make_request("GET", "/api/v3/brokerage/products/BTC-GBP/ticker")
            
            # Extract the best bid and best ask prices
            best_bid = float(ticker_data.get('best_bid', 0))
            best_ask = float(ticker_data.get('best_ask', 0))
            
            # Calculate the mid-market price (average of bid and ask)
            mid_market_price = (best_bid + best_ask) / 2.0
            return mid_market_price
        except Exception as e:
            print(f"Error fetching BTC/GBP price: {e}")
            return 0  # Return 0 if there's an error

# if __name__ == "__main__":
#     try:


#         strategy = CoinbaseBTCStrategy()

#         BTC, GBP = strategy.get_balance()
#         print(f"BTC Balance: {BTC}")
#         print(f"GBP Balance: {GBP}")
#         # mid_market_price = strategy.get_btc_gbp_price()
#         # print(f"price: {mid_market_price}")
      

        

#     except Exception as e:
#         print(f"Strategy execution error: {e}")