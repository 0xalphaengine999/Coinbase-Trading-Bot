import http.client
import json
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
from token_generate import build_jwt 
import time


class CoinbaseBTCStrategy:
    def __init__(self):
        self.jwt_token_candles = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/products/BTC-USD/candles")
        self.jwt_token_accounts = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/accounts")
        self.jwt_token_tickers = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/products/BTC-USD/ticker")
        self.jwt_token_orders = build_jwt(f"POST api.coinbase.com/api/v3/brokerage/orders")
        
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
        
        print(f"{method} {endpoint} {payload}")
        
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

    def calculate_indicators(self, df):
        result_df = df.copy()
        
        result_df.loc[:, 'close'] = pd.to_numeric(result_df['close'], errors='coerce')
        result_df.loc[:, 'ema50'] = result_df['close'].ewm(span=self.ema_window[0], adjust=False).mean()
        result_df.loc[:, 'ema200'] = result_df['close'].ewm(span=self.ema_window[1], adjust=False).mean()

        delta = result_df['close'].diff()
        gain = delta.where(delta > 0, 0)
        loss = -delta.where(delta < 0, 0)
        avg_gain = gain.rolling(self.rsi_period).mean()
        avg_loss = loss.rolling(self.rsi_period).mean()
        
        # Handle division by zero in RSI calculation
        with np.errstate(divide='ignore', invalid='ignore'):
            rs = avg_gain / avg_loss
            result_df.loc[:, 'rsi'] = 100 - (100 / (1 + rs))
        
        # Replace NaN values in RSI with 50 (neutral)
        result_df.loc[:, 'rsi'] = result_df['rsi'].fillna(50)
        
        return result_df

    def generate_signal(self, df):
        latest = df.iloc[-1]
        prev = df.iloc[-2]

        # Entry conditions
        entry_signal = (
            (latest['ema50'] > latest['ema200']) and
            (prev['ema50'] <= prev['ema200']) and  # Fresh crossover
            (45 < latest['rsi'] < 65) and
            (latest['volume'] > 1.2 * df['volume'].rolling(20).mean().iloc[-1])
        )

        # Exit conditions
        exit_signal = (
            (latest['close'] < latest['ema200']) or
            (latest['rsi'] > 70)
        )

        return 'buy' if entry_signal else 'sell' if exit_signal else 'hold'
    
    def place_limit_order(self, product_id, size, price):
        try:
            payload = json.dumps({
                "client_order_id": f"limit-{np.random.randint(100000, 999999)}",
                "product_id": product_id,
                "side": "BUY",
                "order_configuration": {
                "limit_limit_gtd": {
                    "base_size": f"{size:.8f}",
                    "limit_price": f"{price:.2f}",
                    "end_time": (datetime.now() + timedelta(hours=1)).isoformat(),
                    "post_only": True
                }
                }
            })
            response = self.make_request("POST", "/api/v3/brokerage/orders", payload)
            print(f"Limit order response: {response}")
            return response.get("order_id")
        except Exception as e:
            print(f"Error placing limit order: {e}")
            return None
    
    def place_stop_order(self, product_id, size, stop_price):
        try:
            payload = json.dumps({
                "client_order_id": f"stop-{np.random.randint(100000, 999999)}",
                "product_id": product_id,
                "side": "SELL",
                "order_configuration": {
                    "stop_limit_gtd": {
                        "base_size": f"{size:.8f}",
                        "stop_price": f"{stop_price:.2f}",
                        "limit_price": f"{stop_price * 0.99:.2f}",  # Set limit price slightly below stop price
                        "end_time": (datetime.now() + timedelta(days=30)).isoformat()
                    }
                }
            })
            response = self.make_request("POST", "/api/v3/brokerage/orders", payload)
            print(f"Stop order response: {response}")
            return response.get("order_id")
        except Exception as e:
            print(f"Error placing stop order: {e}")
            return None
    
    def simulate_oco(self, product_id, size, entry_price, sl_price, tp_price):
        limit_order_id = self.place_limit_order(product_id, size, entry_price)
        stop_order_id = self.place_stop_order(product_id, size, sl_price)
        
        if not limit_order_id or not stop_order_id:
            print("Failed to place one or both orders")
            return
        
        print(f"Placed Take-Profit Order: {limit_order_id}")
        print(f"Placed Stop-Loss Order: {stop_order_id}")

        # Monitor orders
        try:
            while True:
                time.sleep(5)  # Check every 5 seconds
                limit_status = self.make_request("GET", f"/api/v3/brokerage/orders/{limit_order_id}")
                stop_status = self.make_request("GET", f"/api/v3/brokerage/orders/{stop_order_id}")

                if limit_status.get("status") == "FILLED":
                    print("Take-Profit filled, canceling Stop-Loss...")
                    self.make_request("POST", f"/api/v3/brokerage/orders/{stop_order_id}/cancel")
                    break

                if stop_status.get("status") == "FILLED":
                    print("Stop-Loss filled, canceling Take-Profit...")
                    self.make_request("POST", f"/api/v3/brokerage/orders/{limit_order_id}/cancel")
                    break
        except Exception as e:
            print(f"Error monitoring orders: {e}")
    
    # Execute a trade
    def execute_trade(self, signal, df, product_id="BTC-USD"):
        
        if signal == 'buy':
            print("🟢Executing BUY signal")
            try:
                accounts = self.make_request("GET", "/api/v3/brokerage/accounts")
                print("Account balance:", accounts)
                usd_balance = next((acc['available_balance']['value'] for acc in accounts['accounts'] if acc['currency'] == "USDT"), 0)
                usd_balance = float(usd_balance)
                
                print("USD balance:", usd_balance)
                if usd_balance <= 0:
                    print("Insufficient USD balance.")
                    return

                # Fetch current price
                ticker = self.make_request("GET", f"/api/v3/brokerage/products/{product_id}/ticker")
                
                bid_price = float(ticker['best_bid'])
                ask_price = float(ticker['best_ask'])
                spread = ask_price - bid_price
                print(f"Bid: {bid_price}, Ask: {ask_price}, Spread: {spread}")
                
                price = ask_price

                atr = self.calculate_atr(df)
                sl_price = price - (1.5 * atr.iloc[-1])
                tp_price = price + (3 * atr.iloc[-1])   # Take-profit price
                position_size = (self.portfolio_risk * usd_balance) / (price - sl_price)

                # Check for minimum order size
                if position_size * price < 10:  # Assuming minimum order is $10
                    print(f"Position size too small: ${position_size * price:.2f}")
                    return

                trade_volume = position_size * price
                fees = self.calculate_fees(trade_volume, is_maker=True)
                print(f"Estimated fees: {fees:.2f} USD")

                position_size -= fees / price
                print(f"Buying {position_size:.8f} BTC at {ask_price:.2f}, SL={sl_price:.2f}, TP={tp_price:.2f}")

                self.simulate_oco(product_id, position_size, ask_price, sl_price, tp_price)
                
            except Exception as e:
                print(f"Error executing buy trade: {e}")

        elif signal == 'sell':
            print("🔴Executing SELL signal")
            # try:
            #     # Get BTC balance
            #     accounts = self.make_request("GET", "/api/v3/brokerage/accounts")
            #     btc_balance = next((acc['available_balance']['value'] for acc in accounts['accounts'] if acc['currency'] == "BTC"), 0)
            #     btc_balance = float(btc_balance)
                
            #     if btc_balance <= 0:
            #         print("No BTC balance to sell.")
            #         return
                
            #     # Fetch current price
            #     ticker = self.make_request("GET", f"/api/v3/brokerage/products/{product_id}/ticker")
            #     bid_price = float(ticker['best_bid'])
                
            #     print(f"Selling {btc_balance:.8f} BTC at {bid_price:.2f}")
                
            #     # Place market sell order
            #     payload = json.dumps({
            #         "client_order_id": f"sell-{np.random.randint(100000, 999999)}",
            #         "product_id": product_id,
            #         "side": "SELL",
            #         "order_configuration": {
            #             "market_market_ioc": {
            #                 "base_size": f"{btc_balance:.8f}"
            #             }
            #         }
            #     })
                
            #     response = self.make_request("POST", "/api/v3/brokerage/orders", payload)
            #     print(f"Sell order response: {response}")
                
            # except Exception as e:
            #     print(f"Error executing sell trade: {e}")

    def calculate_atr(self, df, period=14):
        # Create an explicit copy to avoid view vs copy issues
        df_copy = df.copy()
        
        # Convert columns to numeric using .loc for proper assignment
        df_copy.loc[:, 'high'] = pd.to_numeric(df_copy['high'], errors='coerce')
        df_copy.loc[:, 'low'] = pd.to_numeric(df_copy['low'], errors='coerce')
        df_copy.loc[:, 'close'] = pd.to_numeric(df_copy['close'], errors='coerce')
        
        # Drop NaN values without using inplace
        df_copy = df_copy.dropna(subset=['high', 'low', 'close'])
        
        # Calculate true range
        high_low = df_copy['high'] - df_copy['low']
        high_close = (df_copy['high'] - df_copy['close'].shift()).abs()
        low_close = (df_copy['low'] - df_copy['close'].shift()).abs()
        
        # Use pandas concat with axis=1 to combine the series
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        
        # Calculate ATR
        atr = tr.rolling(window=period).mean()
        
        return atr
    def get_accounts(self):
        accounts = self.make_request("GET", "/api/v3/brokerage/accounts")
        print("Account balance:", accounts)   

        usd_balance = next((acc['available_balance']['value'] for acc in accounts['accounts'] if acc['currency'] == "USD"), 0)
        usd_balance = float(usd_balance)
                
        print("USD balance:", usd_balance)    
        with open('accounts.json', 'w') as f:
            json.dump(accounts, f)
if __name__ == "__main__":
    try:


       
        strategy = CoinbaseBTCStrategy()
        # strategy.get_accounts()

        print("Fetching historical data...")
        df = strategy.get_historical_data()
        print("Calculating indicators...")
        df = strategy.calculate_indicators(df)
        print("Generating signal...")
        signal = strategy.generate_signal(df)
        print(f"Signal: {signal}")
        
        if signal != 'hold':
            print(f"Executing {signal} trade...")
            strategy.execute_trade(signal, df)
        else:
            print("No trade signal. Holding current position.")
            
    except Exception as e:
        print(f"Strategy execution error: {e}")