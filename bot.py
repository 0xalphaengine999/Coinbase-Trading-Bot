import os
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from dotenv import load_dotenv
import asyncio
import platform
import dotenv
import os
from utils import send_to_telegram
import json
from strategy import CoinbaseSOLStrategy
import requests

dotenv.load_dotenv()

if platform.system() == 'Windows':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# Load environment variables
load_dotenv()

BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
url = "https://climbing-lemming-slightly.ngrok-free.app/signal" 

strategy = CoinbaseSOLStrategy()

async def echo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 <b>Hello!</b> I'm your SOL-USDT Trading Bot.\n\n"
        "⚙️ <b>Commands:</b>\n"
        "/bot_on – Enable the bot\n"
        "/bot_off – Disable the bot\n"
        "/manual_stop – Stop manual trading\n"
        "/manual_start – Start manual trading\n\n"
        "/balance – Check your balance\n"
        "/price – Get the current SOL price\n"
        "/fees – Check your trading fees\n\n"
        "Let me know how I can assist you today!",
        parse_mode="HTML"
    )

async def help_command(update: Update, context):
    await update.message.reply_text(
        "👋 <b>Hello!</b> I'm your SOL-USDT Trading Bot.\n\n"
        "⚙️ <b>Commands:</b>\n"
        "/bot_on – Enable the bot\n"
        "/bot_off – Disable the bot\n\n"
        "/manual_stop – Stop manual trading\n"
        "/manual_start – Start manual trading\n\n"
        "/balance – Check your balance\n"
        "/price – Get the current SOL price\n"
        "/fees – Check your trading fees\n\n"
        "Let me know how I can assist you today!",
        parse_mode="HTML"
    )

async def manual_stop(update: Update, context):
    data = "SELL"
    response = requests.post(url, data=data)
    print(response.text)
    message = "<b>Manual trade stopped.</b>"
    await update.message.reply_text(message, parse_mode="HTML")

async def manual_start(update: Update, context):
    data = "BUY"
    response = requests.post(url, data=data)
    print(response.text)
    message = "<b>Manual trade initiated.</b>"
    await update.message.reply_text(message, parse_mode="HTML")

async def trade_command(update: Update, context):
    config = {}
    config["trading_enabled"] = True

    with open("config.json", "w") as f:
        json.dump(config, f, indent=4)
        
    message = "<b>🟢 Trading Enabled:</b> Trading bot is now enabled."
    send_to_telegram(message)
    await update.message.reply_text("Trading started!")

async def price_command(update: Update, context):
    sol_price = strategy.get_sol_usdt_price()
    message = f"💰 Current SOL Price: <code>{sol_price} USDT</code>"
    await update.message.reply_text(message, parse_mode="HTML")

async def balance_command(update: Update, context):
    USDT_balance, SOL_balance = strategy.get_balance()
    message = f"""
    <b>💰 Current Balances:</b>
    <b>USDT:</b> <code>{USDT_balance} USDT</code>
    <b>SOL:</b> <code>{SOL_balance} SOL</code>
    """
    await update.message.reply_text(message, parse_mode="HTML")

async def fees_command(update: Update, context):
    fee_tier = strategy.get_fee_tier()
    if fee_tier:
        message = f"""
        <b>💰 Fee Information:</b>
        <b>Tier:</b> <code>{fee_tier['tier']}</code>
        <b>Maker Fee:</b> <code>{fee_tier['maker_fee']*100}%</code>
        <b>Taker Fee:</b> <code>{fee_tier['taker_fee']*100}%</code>
        <b>Current Volume:</b> <code>{fee_tier['volume']} USDT</code>
        <b>Volume Range:</b> <code>{fee_tier['volume_range']['from']} - {fee_tier['volume_range']['to']} USDT</code>
        """
    else:
        message = "❌ Unable to fetch fee information."
    await update.message.reply_text(message, parse_mode="HTML")

async def stop_command(update: Update, context):
    config = {}
    config["trading_enabled"] = False

    with open("config.json", "w") as f:
        json.dump(config, f, indent=4)

    message = "<b>🔴 Trading Disabled:</b> Trading bot is now disabled."
    send_to_telegram(message)
    await update.message.reply_text("Trading stopped!")

def main():
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("manual_start", manual_start))
    app.add_handler(CommandHandler("manual_stop", manual_stop))
    app.add_handler(CommandHandler("bot_on", trade_command))
    app.add_handler(CommandHandler("bot_off", stop_command))
    app.add_handler(CommandHandler("price", price_command))
    app.add_handler(CommandHandler("balance", balance_command))
    app.add_handler(CommandHandler("fees", fees_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, echo))

    print("Bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()
