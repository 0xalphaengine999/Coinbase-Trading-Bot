import http.client
import json
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
from token_generate import build_jwt 
import time
import uuid
from utils import send_to_telegram

class CoinbaseSOLStrategy:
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
        self.jwt_token_candles = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/products/SOL-USDT/candles")
        self.jwt_token_accounts = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/accounts")
        self.jwt_token_tickers = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/products/SOL-USDT/ticker")
        self.jwt_token_orders = build_jwt(f"POST api.coinbase.com/api/v3/brokerage/orders")
        self.jwt_token_permissions = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/key_permissions")
        self.jwt_token_current_margin_window = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/cfm/intraday/current_margin_window")      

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
    
    def get_permissions(self):
        permissions = self.make_request("GET", "/api/v3/brokerage/key_permissions")
        print(permissions)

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
        elif "permissions" in endpoint:
            self.set_token_headers(self.jwt_token_permissions)
        elif "current_margin_window" in endpoint:
            self.set_token_headers(self.jwt_token_current_margin_window)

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


    def trade_buy(self, amount):
        client_order_id = str(uuid.uuid4())  
        order_data = json.dumps({
            "side": "BUY",
            "product_id": "SOL-USDT",
            "order_configuration": {
                "market_market_ioc": {
                    "quote_size": str(amount)
                }
            },
            "client_order_id": client_order_id,
        })

        response = self.make_request("POST", "/api/v3/brokerage/orders", order_data)
        print(response)
        
    def trade_sell(self, amount):
        client_order_id = str(uuid.uuid4())  
        order_data = json.dumps({
            "side": "SELL",
            "product_id": "SOL-USDT",
            "order_configuration": {
                "market_market_ioc": {
                    "base_size": str(amount)
                }
            },
            "client_order_id": client_order_id,
        })

        response = self.make_request("POST", "/api/v3/brokerage/orders", order_data)
        print(response)

    def get_balance(self):
        accounts = self.make_request("GET", "/api/v3/brokerage/accounts")

        with open("accounts.json", "w") as f:
            json.dump(accounts, f, indent=4)

        USDT_balance = next((acc['available_balance']['value'] for acc in accounts['accounts'] if acc['currency'] == "USDT"), 0)
        USDT_balance = float(USDT_balance)
       
        SOL_balance = next((acc['available_balance']['value'] for acc in accounts['accounts'] if acc['currency'] == "SOL"), 0)
        SOL_balance = float(SOL_balance)    
        
        return (USDT_balance, SOL_balance)
    
    def get_sol_usdt_price(self):
        """Fetch the current SOL/USDT price."""
        try:
            ticker_data = self.make_request("GET", "/api/v3/brokerage/products/SOL-USDT/ticker")
            
            best_bid = float(ticker_data.get('best_bid', 0))
            best_ask = float(ticker_data.get('best_ask', 0))
            
            mid_market_price = (best_bid + best_ask) / 2.0
            return mid_market_price
        except Exception as e:
            print(f"Error fetching SOL/USDT price: {e}")
            return 0

    def calculate_trade_fee(self, amount, price, is_maker=True):
        """Calculate the fee for a trade."""
        try:
            fee_tier = self.get_fee_tier()
            if fee_tier:
                fee_rate = fee_tier['maker_fee'] if is_maker else fee_tier['taker_fee']
                trade_value = amount * price
                fee_amount = trade_value * fee_rate
                return {
                    'fee_amount': fee_amount,
                    'fee_rate': fee_rate,
                    'trade_value': trade_value,
                    'tier': fee_tier['tier']
                }
            return None
        except Exception as e:
            print(f"Error calculating fee: {e}")
            return None

    def buy_sol_usdt_perp(self, amount):
        try:
            current_price = self.get_sol_usdt_price()
            fee_info = self.calculate_trade_fee(amount, current_price, is_maker=False)
            
            client_order_id = str(uuid.uuid4())  
            order_data = json.dumps({
                "side": "BUY",
                "product_id": "SOL-USDT",
                "order_configuration": {
                    "market_market_ioc": {
                        "base_size": str(amount)
                    }
                },
                "client_order_id": client_order_id,
                "leverage": "10",
            })  

            response = self.make_request("POST", "/api/v3/brokerage/orders", order_data)
            
            if not response.get('success', True):
                error = response.get('error_response', {})
                error_type = error.get('error', 'UNKNOWN_ERROR')
                error_message = error.get('message', 'Unknown error occurred')
                
                if error_type == 'INSUFFICIENT_FUND':
                    message = f"""
                    <b>⚠️ Insufficient Funds Error:</b>
                    
                    <b>Error Type:</b> <code>{error_type}</code>
                    <b>Message:</b> <code>{error_message}</code>
                    
                    Please ensure you have sufficient USDT balance to execute this trade.
                    """
                    send_to_telegram(message)
                else:
                    message = f"""
                    <b>⚠️ Trading Error:</b>
                    
                    <b>Error Type:</b> <code>{error_type}</code>
                    <b>Message:</b> <code>{error_message}</code>
                    """
                    send_to_telegram(message)
                
                return False, error_message
            
            # Send trade execution message with fee information
            if fee_info:
                message = f"""
                <b>✅ Buy Order Executed</b>
                
                <b>Amount:</b> <code>{amount} SOL</code>
                <b>Price:</b> <code>{current_price} USDT</code>
                <b>Total Value:</b> <code>{fee_info['trade_value']:.2f} USDT</code>
                
                <b>Fee Information:</b>
                <b>Fee Tier:</b> <code>{fee_info['tier']}</code>
                <b>Fee Rate:</b> <code>{fee_info['fee_rate']*100:.3f}%</code>
                <b>Fee Amount:</b> <code>{fee_info['fee_amount']:.2f} USDT</code>
                """
                send_to_telegram(message)
            
            return True, response

        except Exception as e:
            error_message = f"Error during buy order: {str(e)}"
            message = f"""
            <b>⚠️ Trading Error:</b>
            
            <b>Error:</b> <code>{error_message}</code>
            """
            send_to_telegram(message)
            return False, error_message

    def sell_sol_usdt_perp(self, amount):
        try:
            current_price = self.get_sol_usdt_price()
            fee_info = self.calculate_trade_fee(amount, current_price, is_maker=False)
            
            client_order_id = str(uuid.uuid4())  
            order_data = json.dumps({
                "side": "SELL",
                "product_id": "SOL-USDT",  
                "order_configuration": {
                    "market_market_ioc": {
                        "base_size": str(amount)
                    }
                },
                "client_order_id": client_order_id,
                "leverage": "10", 
            })  
            
            response = self.make_request("POST", "/api/v3/brokerage/orders", order_data)
            
            if not response.get('success', True):
                error = response.get('error_response', {})
                error_type = error.get('error', 'UNKNOWN_ERROR')
                error_message = error.get('message', 'Unknown error occurred')
                
                if error_type == 'INSUFFICIENT_FUND':
                    message = f"""
                    <b>⚠️ Insufficient Funds Error:</b>
                    
                    <b>Error Type:</b> <code>{error_type}</code>
                    <b>Message:</b> <code>{error_message}</code>
                    
                    Please ensure you have sufficient SOL balance to execute this trade.
                    """
                    send_to_telegram(message)
                else:
                    message = f"""
                    <b>⚠️ Trading Error:</b>
                    
                    <b>Error Type:</b> <code>{error_type}</code>
                    <b>Message:</b> <code>{error_message}</code>
                    """
                    send_to_telegram(message)
                
                return False, error_message
            
            # Send trade execution message with fee information
            if fee_info:
                message = f"""
                <b>✅ Sell Order Executed</b>
                
                <b>Amount:</b> <code>{amount} SOL</code>
                <b>Price:</b> <code>{current_price} USDT</code>
                <b>Total Value:</b> <code>{fee_info['trade_value']:.2f} USDT</code>
                
                <b>Fee Information:</b>
                <b>Fee Tier:</b> <code>{fee_info['tier']}</code>
                <b>Fee Rate:</b> <code>{fee_info['fee_rate']*100:.3f}%</code>
                <b>Fee Amount:</b> <code>{fee_info['fee_amount']:.2f} USDT</code>
                """
                send_to_telegram(message)
            
            return True, response

        except Exception as e:
            error_message = f"Error during sell order: {str(e)}"
            message = f"""
            <b>⚠️ Trading Error:</b>
            
            <b>Error:</b> <code>{error_message}</code>
            """
            send_to_telegram(message)
            return False, error_message

    def get_transaction_summary(self):
        """Get transaction summary including fees from Coinbase."""
        try:
            self.jwt_token_transaction = build_jwt(f"GET api.coinbase.com/api/v3/brokerage/transaction_summary")
            self.set_token_headers(self.jwt_token_transaction)
            
            response = self.make_request("GET", "/api/v3/brokerage/transaction_summary?product_type=SPOT")
            print(response)  # Print the raw response for debugging
            
            # Extract relevant fee information
            if response:
                fees = {
                    'total_fees': response.get('total_fees', 0),
                    'total_volume': response.get('total_volume', 0),
                    'fee_tier': response.get('fee_tier', {}),
                    'advanced_trade_only_volume': response.get('advanced_trade_only_volume', 0),
                    'advanced_trade_only_fees': response.get('advanced_trade_only_fees', 0),
                    'total_balance': response.get('total_balance', '0')
                }
                return fees
            return None
            
        except Exception as e:
            print(f"Error getting transaction summary: {e}")
            return None

    def get_fee_tier(self):
        """Get current fee tier based on trading volume."""
        try:
            summary = self.get_transaction_summary()
            if summary and 'fee_tier' in summary:
                fee_tier = summary['fee_tier']
                return {
                    'tier': fee_tier.get('pricing_tier', 'Unknown'),
                    'maker_fee': float(fee_tier.get('maker_fee_rate', 0)),
                    'taker_fee': float(fee_tier.get('taker_fee_rate', 0)),
                    'volume': summary['total_volume'],
                    'volume_range': {
                        'from': fee_tier.get('usd_from', '0'),
                        'to': fee_tier.get('usd_to', '0')
                    }
                }
            return None
            
        except Exception as e:
            print(f"Error getting fee tier: {e}")
            return None

# if __name__ == "__main__":
#     try:
#         strategy = CoinbaseSOLStrategy()
#         strategy.get_fee_tier()

# #         SOL_USDT_PRICE = strategy.get_sol_usdt_price()
# #         print(f"SOL-USDT Price: {SOL_USDT_PRICE}")
     
     

#     except Exception as e:
#         print(f"Strategy execution error: {e}")