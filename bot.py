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



dotenv.load_dotenv()


if platform.system() == 'Windows':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# Load environment variables
load_dotenv()

BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')



async def echo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 <b>Hello!</b> I'm your Trading Bot.\n\n"
        "⚙️ <b>Commands:</b>\n"
        "/trade – Enable the bot\n"
        "/stop – Disable the bot\n\n"
        "Let me know how I can assist you today!",
        parse_mode="HTML"
    )

  


async def help_command(update: Update, context):
    await update.message.reply_text(
        "👋 <b>Hello!</b> I'm your Trading Bot.\n\n"
        "⚙️ <b>Commands:</b>\n"
        "/trade – Enable the bot\n"
        "/stop – Disable the bot\n\n"
        "Let me know how I can assist you today!",
        parse_mode="HTML"
    )

async def trade_command(update: Update, context):


    config = {}
    config["trading_enabled"] = True

    with open("config.json", "w") as f:
        json.dump(config, f, indent=4)
        
    message = "<b>🟢 Trading Enabled:</b> Trading bot is now enabled."

    send_to_telegram(message)
    await update.message.reply_text("Trading started!")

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

    app.add_handler(CommandHandler("trade", trade_command))
    app.add_handler(CommandHandler("stop", stop_command))

    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, echo))

    print("Bot is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
