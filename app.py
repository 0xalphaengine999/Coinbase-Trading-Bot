from flask import Flask, request, jsonify
from strategy import CoinbaseSOLStrategy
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

strategy = CoinbaseSOLStrategy()





@app.route('/')
def home():
    return jsonify({"message": "Coinbase SOL-USDT Trading Bot API is running!"})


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
    USDT_balance, SOL_balance = strategy.get_balance()
    trading_sol_size = round(SOL_balance, 3)

    print("USDT Balance:", USDT_balance)
    print("SOL Balance:", SOL_balance)
    if signal == "BUY":
        entry_price = strategy.get_sol_usdt_price()
        message = f"""
        <b>🚨 NEW TRADING SIGNAL ALERT 🚨</b>

        <b> Current USDT Balance:</b> <code>{USDT_balance} USDT</code>
        <b> Current SOL Balance:</b> <code>{SOL_balance} SOL</code>

        <b>🟢 Signal:</b> <code>BUY</code>
        <b>💰 Entry Price:</b> <code>{entry_price} USDT</code>
        <b>⏰ Time:</b> <code>{datetime.now().isoformat()}</code>
        <b>💱 Asset:</b> <code>SOL/USDT</code>
        <b>💸 Amount:</b> <code>{trading_sol_size} SOL</code>

        <b>📊 Strategy Triggered. Executing trade...</b>
        """

        with open("config.json", "r") as f:
            config = json.load(f)
        config["USDT_balance"] = USDT_balance
        with open("config.json", "w") as f:
            json.dump(config, f, indent=4)

        try:   
            success, response = strategy.buy_sol_usdt_perp(trading_sol_size)
            if not success:
                return jsonify({"message": "Trade failed", "error": response}), 400
        except Exception as e:
            print(f"Strategy execution error: {e}")
            message = f"""
            <b>🚨 NEW TRADING SIGNAL ALERT 🚨</b>
            <b>⚠️ Error:</b> <code>{e}</code>
            """
            return jsonify({"message": "Trade failed", "error": str(e)}), 400

    elif signal == "SELL":
        
        if SOL_balance == 0:
            message = f"""
            <b>🚨 NEW TRADING SIGNAL ALERT 🚨</b>
            <b>⚠️ Error:</b> <code>No SOL balance available to sell.</code>
            """
            send_to_telegram(message)
            return jsonify({"message": "No SOL balance available to sell."}), 400
        
        message = f"""
        <b>🚨 NEW TRADING SIGNAL ALERT 🚨</b>

        <b> Current USDT Balance:</b> <code>{USDT_balance} USDT</code>
        <b> Current SOL Balance:</b> <code>{SOL_balance} SOL</code>

        <b>🔴 Signal:</b> <code>SELL</code>
        <b>⏰ Time:</b> <code>{datetime.now().isoformat()}</code>
        <b>💱 Asset:</b> <code>SOL/USDT</code>
        <b>💸 Amount:</b> <code>{SOL_balance} SOL</code>

        <b>📊 Strategy Triggered. Executing trade...</b>
        """
        try:
            success, response = strategy.sell_sol_usdt_perp(trading_sol_size)
            if not success:
                return jsonify({"message": "Trade failed", "error": response}), 400
        except Exception as e:
            print(f"Strategy execution error: {e}")
            message = f"""
            <b>🚨 NEW TRADING SIGNAL ALERT 🚨</b>
            <b>⚠️ Error:</b> <code>{e}</code>
            """
            return jsonify({"message": "Trade failed", "error": str(e)}), 400

    send_to_telegram(message)
    USDT_balance, SOL_balance = strategy.get_balance()

    if signal == "BUY":

        message = f"""
        <b> BALANCE STATUS:</b>

        <b> USDT Balance:</b> <code>{USDT_balance} USDT</code>
        <b> SOL Balance:</b> <code>{SOL_balance} SOL</code>
        """
        send_to_telegram(message)
    elif signal == "SELL":
        with open("config.json", "r") as f:
            config = json.load(f)
        buy_USDT_balance = config["USDT_balance"]

        message = f"""
        <b> BALANCE STATUS:</b>

        <b> USDT Balance:</b> <code>{USDT_balance} USDT</code>
        <b> SOL Balance:</b> <code>{SOL_balance} SOL</code>
        """
        send_to_telegram(message)
        
        if USDT_balance > buy_USDT_balance:
            profit = USDT_balance - buy_USDT_balance
            message = f"""
            <b>🟢 Profit Report:</b>

            <b>💰 Profit Amount:</b> <code>{profit} USDT</code>
            <b>📈 Status:</b> <code>Successful Trade</code>
            """
            send_to_telegram(message)
        else:
            loss = buy_USDT_balance - USDT_balance
            message = f"""
            <b>🔻 Loss Report:</b>

            <b>💸 Loss Amount:</b> <code>{loss} USDT</code>
            <b>📉 Status:</b> <code>Unfavorable Trade</code>
            """
            send_to_telegram(message)



    return jsonify({"message": "Signal received", "body": body}), 200

if __name__ == '__main__':
    
    app.run(debug=True, port=5000)