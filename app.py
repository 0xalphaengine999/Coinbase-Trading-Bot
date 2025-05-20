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





@app.route('/')
def home():
    return jsonify({"message": "Coinbase Trading Bot API is running!"})


@app.route('/signal', methods=['POST'])
def catch_signal():
    """Execute a trade based on the signal."""
    with open("config.json", "r") as f:
        config = json.load(f)
    TRADING_ENABLED = config["trading_enabled"]


    if not TRADING_ENABLED:
        message = "<b>🔴 Trading Disabled:</b> Trading bot is currently disabled." \
                "\n\nTo enable trading, please send the command /trade in your trading bot."
        send_to_telegram(message)
        
        return jsonify({"message": "Trading is disabled."}), 403
    
    body = request.data.decode("utf-8").strip()
    signal = body
    print("Signal:", signal)

    message = ""
    GBP_balance, BTC_balance = strategy.get_balance()

    print("GBP Balance:", GBP_balance)
    print("BTC Balance:", BTC_balance)
    if signal == "BUY":
        trading_amount = round(0.3 * GBP_balance, 2)
        entry_price = strategy.get_btc_gbp_price()
        message = f"""
        <b>🚨 NEW TRADING SIGNAL ALERT 🚨</b>


        <b> Current GBP Balance:</b> <code>{GBP_balance} GBP</code>
        <b> Current BTC Balance:</b> <code>{BTC_balance} BTC</code>

        <b>🟢 Signal:</b> <code>BUY</code>
        <b>💰 Entry Price:</b> <code>{entry_price} GBP</code>
        <b>⏰ Time:</b> <code>{datetime.now().isoformat()}</code>
        <b>💱 Asset:</b> <code>BTC/GBP</code>
        <b>💸 Amount:</b> <code>{trading_amount} GBP</code>

        <b>📊 Strategy Triggered. Executing trade...</b>
        """

        with open("config.json", "r") as f:
            config = json.load(f)
        config["GBP_balance"] = GBP_balance
        with open("config.json", "w") as f:
            json.dump(config, f, indent=4)


        try :   
            strategy.trade_buy(trading_amount)
        except Exception as e:
            print(f"Strategy execution error: {e}")
            message = f"""
            <b>🚨 NEW TRADING SIGNAL ALERT 🚨</b>
            <b>⚠️ Error:</b> <code>{e}</code>
            """
        with open("config.json", "r") as f:
            config = json.load(f)
        




    elif signal == "SELL":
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

    if signal == "BUY":

        message = f"""
        <b> BALANCE STATUS:</b>

        <b> GBP Balance:</b> <code>{GBP_balance} GBP</code>
        <b> BTC Balance:</b> <code>{BTC_balance} BTC</code>
        """
        send_to_telegram(message)
    elif signal == "SELL":
        with open("config.json", "r") as f:
            config = json.load(f)
        buy_GBP_balance = config["GBP_balance"]

        message = f"""
        <b> BALANCE STATUS:</b>

        <b> GBP Balance:</b> <code>{GBP_balance} GBP</code>
        <b> BTC Balance:</b> <code>{BTC_balance} BTC</code>
        """
        send_to_telegram(message)
        
        if GBP_balance > buy_GBP_balance:
            profit = GBP_balance - buy_GBP_balance
            message = f"""
            <b>🟢 Profit Report:</b>

            <b>💰 Profit Amount:</b> <code>{profit} GBP</code>
            <b>📈 Status:</b> <code>Successful Trade</code>
            """
            send_to_telegram(message)
        else:
            loss = buy_GBP_balance - GBP_balance
            message = f"""
            <b>🔻 Loss Report:</b>

            <b>💸 Loss Amount:</b> <code>{loss} GBP</code>
            <b>📉 Status:</b> <code>Unfavorable Trade</code>
            """
            send_to_telegram(message)



    return jsonify({"message": "Signal received", "body": body}), 200

if __name__ == '__main__':
    
    app.run(debug=True, port=5000)