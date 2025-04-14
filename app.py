from flask import Flask, request, jsonify
from strategy import CoinbaseBTCStrategy
import requests
from datetime import datetime
from threading import Timer
import dotenv
import os
from utils import send_to_telegram

from threading import Thread
import json



dotenv.load_dotenv()


app = Flask(__name__)

strategy = CoinbaseBTCStrategy()



def schedule_rebuild_jwt():
    strategy.rebuild_jwt()
    Timer(1800, schedule_rebuild_jwt).start()

schedule_rebuild_jwt()


@app.route('/')
def home():
    return jsonify({"message": "Coinbase Trading Bot API is running!"})


@app.route('/signal', methods=['POST'])
def catch_signal():
    """Execute a trade based on the signal."""
    with open("config.json", "r") as f:
        config = json.load(f)
    TRADING_ENABLED = config["trading_enabled"]
    print(TRADING_ENABLED)


    if not TRADING_ENABLED:
        message = "<b>🔴 Trading Disabled:</b> Trading bot is currently disabled." \
                "\n\nTo enable trading, please send the command /trade in your trading bot."
        send_to_telegram(message)
        
        return jsonify({"message": "Trading is disabled."}), 403
    
    body = request.data.decode("utf-8").strip()
    print("Parsed Text Body:", body)

    json_body = request.get_json()

    signal = json_body.get("order")
    print("Signal:", signal)

    message = ""
    GBP_balance, BTC_balance = strategy.get_balance()

    print("GBP Balance:", GBP_balance)
    print("BTC Balance:", BTC_balance)
    if signal == "buy":
        trading_amount = round(0.3 * GBP_balance, 2)
        message = f"""
        <b>🚨 NEW TRADING SIGNAL ALERT 🚨</b>


        <b> Current GBP Balance:</b> <code>{GBP_balance} GBP</code>
        <b> Current BTC Balance:</b> <code>{BTC_balance} BTC</code>

        <b>🟢 Signal:</b> <code>BUY</code>
        <b>⏰ Time:</b> <code>{datetime.now().isoformat()}</code>
        <b>💱 Asset:</b> <code>BTC/GBP</code>
        <b>💸 Amount:</b> <code>{trading_amount} GBP</code>

        <b>📊 Strategy Triggered. Executing trade...</b>
        """
        try :   
            strategy.trade_buy(trading_amount)
        except Exception as e:
            print(f"Strategy execution error: {e}")
            message = f"""
            <b>🚨 NEW TRADING SIGNAL ALERT 🚨</b>
            <b>⚠️ Error:</b> <code>{e}</code>
            """



    elif signal == "sell":
        if BTC_balance == 0:
            message = f"""
            <b>🚨 NEW TRADING SIGNAL ALERT 🚨</b>
            <b>⚠️ Error:</b> <code>No BTC balance available to sell.</code>
            """
            send_to_telegram(message)
            return jsonify({"message": "No BTC balance available to sell."}), 400
        
        message = f"""
        <b>🚨 NEW TRADING SIGNAL ALERT 🚨</b>

        <b> Current GBP Balance:</b> <code>{GBP_balance} GBP</code>
        <b> Current BTC Balance:</b> <code>{BTC_balance} BTC</code>

        <b>🔴 Signal:</b> <code>SELL</code>
        <b>⏰ Time:</b> <code>{datetime.now().isoformat()}</code>
        <b>💱 Asset:</b> <code>BTC/GBP</code>
        <b>💸 Amount:</b> <code>{BTC_balance} BTC</code>

        <b>📊 Strategy Triggered. Executing trade...</b>
        """
        try:
            strategy.trade_sell(BTC_balance)
        except Exception as e:
            print(f"Strategy execution error: {e}")
            message = f"""
            <b>🚨 NEW TRADING SIGNAL ALERT 🚨</b>
            <b>⚠️ Error:</b> <code>{e}</code>
            """

    send_to_telegram(message)
    GBP_balance, BTC_balance = strategy.get_balance()

    message = f"""
    <b> BALANCE STATUS:</b>

    <b> GBP Balance:</b> <code>{GBP_balance} GBP</code>
    <b> BTC Balance:</b> <code>{BTC_balance} BTC</code>
    """
    send_to_telegram(message)

    return jsonify({"message": "Signal received", "body": body}), 200

if __name__ == '__main__':
    
    app.run(debug=True, port=5000)