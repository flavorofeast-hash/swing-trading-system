#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import os
import requests
from datetime import datetime
from src.data.data_ingestion import DataIngestion
from src.screeners.master_screener import MasterScreener
from src.utils.logger import get_logger

logger = get_logger("auto_alert")

# ========== YOUR TELEGRAM CONFIG ==========
TELEGRAM_BOT_TOKEN = "***REDACTED_TELEGRAM_BOT_TOKEN***"  # e.g., "123456789:ABCdefGHIjklMNOpqrSTUvwxyz"
TELEGRAM_CHAT_ID = "***REDACTED_TELEGRAM_CHAT_ID***"      # e.g., "123456789" or "@yourchannel"
# ==========================================

def send_telegram(message: str) -> bool:
    """Send message via Telegram Bot API"""
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": message,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True
        }
        response = requests.post(url, json=payload, timeout=30)
        if response.status_code == 200:
            logger.info("Telegram alert sent successfully")
            return True
        else:
            logger.error(f"Telegram failed: {response.text}")
            return False
    except Exception as e:
        logger.error(f"Telegram error: {e}")
        return False

def format_alert(stock: dict, rank: int) -> str:
    """Format a single stock alert for Telegram"""
    risk = stock['entry_price'] - stock['stop_loss']
    return f"""🎯 *TRADE #{rank}*

📊 *{stock['symbol']}*
⭐ Score: {stock['master_score']}/65 | R:R {stock['risk_reward']}:1

💰 *Entry:* Rs.{stock['entry_price']:,.2f}
🛑 *Stop Loss:* Rs.{stock['stop_loss']:,.2f}
🎯 *Target 1:* Rs.{stock['target_1']:,.2f}
🎯 *Target 2:* Rs.{stock['target_2']:,.2f}
🎯 *Target 3:* Rs.{stock['target_3']:,.2f}

📐 *Risk per share:* Rs.{risk:,.2f}
📦 *Setup:* {stock['setup_type'].upper()}

⚠️ *Rules:*
• Position size: Risk 1% of capital
• Time stop: 10 days max
• Book 50% at Target 1
• Trail stop to breakeven after 1R
"""

def run_pipeline():
    """Full automation pipeline"""
    logger.info("=" * 60)
    logger.info("AUTO ALERT PIPELINE STARTED")
    logger.info(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 60)

    # Step 1: Update data
    logger.info("Step 1: Updating market data...")
    ingestion = DataIngestion()
    ingestion.run_full_update()

    # Step 2: Screen stocks
    logger.info("Step 2: Screening stocks...")
    screener = MasterScreener()
    results = screener.screen_universe(ingestion.nifty_50_symbols)

    if not results:
        logger.warning("No setups found today")
        send_telegram("📭 *No trade setups today.*\n\nMarket is choppy. Stay in cash. 💤")
        return

    # Step 3: Rank and pick top 2
    logger.info(f"Step 3: Ranking {len(results)} setups...")
    
    # Composite score: 60% master score + 40% R:R
    for r in results:
        r['composite_score'] = r['master_score'] * 0.6 + r['risk_reward'] * 10 * 0.4
    
    results.sort(key=lambda x: x['composite_score'], reverse=True)
    top_2 = results[:2]

    # Sector check — avoid same sector picks
    sectors = {
        "RELIANCE": "Energy", "ADANIENT": "Diversified", "ADANIPORTS": "Logistics",
        "APOLLOHOSP": "Healthcare", "DRREDDY": "Pharma", "SHRIRAMFIN": "Finance",
        "SBIN": "Bank", "BAJFINANCE": "Finance", "ASIANPAINT": "Consumer",
        "NESTLEIND": "Consumer", "INDUSINDBK": "Bank", "HDFCBANK": "Bank",
        "ICICIBANK": "Bank", "KOTAKBANK": "Bank", "AXISBANK": "Bank",
        "TCS": "IT", "INFY": "IT", "HCLTECH": "IT", "WIPRO": "IT", "TECHM": "IT",
        "MARUTI": "Auto", "TATAMOTORS": "Auto", "BAJAJ-AUTO": "Auto", "HEROMOTOCO": "Auto", "EICHERMOT": "Auto",
        "ITC": "FMCG", "HINDUNILVR": "FMCG", "BRITANNIA": "FMCG", "NESTLEIND": "FMCG",
        "LT": "Infra", "POWERGRID": "Infra", "NTPC": "Infra",
        "ONGC": "Energy", "COALINDIA": "Energy",
        "TITAN": "Consumer", "TATASTEEL": "Metal", "JSWSTEEL": "Metal", "HINDALCO": "Metal",
        "GRASIM": "Diversified", "ULTRACEMCO": "Cement", "UPL": "Chemicals",
        "SUNPHARMA": "Pharma", "CIPLA": "Pharma", "DIVISLAB": "Pharma",
        "BPCL": "Energy",
    }

    # Ensure diversification
    if len(top_2) == 2:
        sym1 = top_2[0]['symbol'].replace('.NS', '')
        sym2 = top_2[1]['symbol'].replace('.NS', '')
        sec1 = sectors.get(sym1, "Other")
        sec2 = sectors.get(sym2, "Other")
        if sec1 == sec2:
            # Find next best from different sector
            for r in results[2:]:
                sym3 = r['symbol'].replace('.NS', '')
                if sectors.get(sym3, "Other") != sec1:
                    top_2[1] = r
                    break

    # Step 4: Send Telegram alert
    logger.info("Step 4: Sending Telegram alert...")
    
    header = f"""📊 *SWING TRADING SYSTEM*
📅 *{datetime.now().strftime('%A, %d %B %Y')}*

🌍 Market: BULLISH
🔍 Setups screened: {len(results)}
🎯 Top picks: {len(top_2)}

"""
    message = header
    for i, stock in enumerate(top_2, 1):
        message += format_alert(stock, i) + "\n"

    message += "⚠️ *Disclaimer:* This is for educational purposes. Do your own due diligence before trading."

    success = send_telegram(message)

    if success:
        logger.info("Alert sent successfully!")
    else:
        logger.error("Failed to send alert")

    logger.info("=" * 60)
    logger.info("PIPELINE COMPLETE")
    logger.info("=" * 60)

if __name__ == "__main__":
    run_pipeline()