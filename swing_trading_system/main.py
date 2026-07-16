#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import argparse
from datetime import datetime

from config.settings import BASE_DIR
from src.utils.database_setup import setup_database
from src.data.data_ingestion import DataIngestion
from src.screeners.master_screener import MasterScreener
from src.backtest.engine import BacktestEngine
from src.utils.logger import get_logger

logger = get_logger("main")

def print_banner():
    print("\n" + "="*60)
    print("       PROFESSIONAL SWING TRADING SYSTEM")
    print("       Institutional-Grade Framework")
    print("="*60 + "\n")

def init_system():
    print("Initializing system...")
    setup_database()
    print("System initialized!")

def update_data():
    print("Updating market data...")
    ingestion = DataIngestion()
    ingestion.run_full_update()

def run_screening():
    print("Running screening engine...")
    screener = MasterScreener()
    ingestion = DataIngestion()
    results = screener.screen_universe(ingestion.nifty_50_symbols)
    
    if not results:
        print("\nNo qualified setups found today.")
        return
    
    print("\n" + "="*80)
    print(f"   SCREENING RESULTS - {len(results)} QUALIFIED SETUPS")
    print("="*80)
    print(f"{'Symbol':<12} {'Score':>6} {'Entry':>12} {'Stop':>12} {'R:R':>6} {'Setup':>12}")
    print("-"*80)
    for r in results[:15]:
        print(f"{r['symbol']:<12} {r['master_score']:>6} Rs.{r['entry_price']:>9.2f} Rs.{r['stop_loss']:>9.2f} {r['risk_reward']:>6.2f} {r['setup_type']:>12}")
    print("="*80)

def run_backtest():
    print("Running backtest...")
    engine = BacktestEngine(strategy=None, initial_capital=500000)
    print("Requires historical data")

def launch_dashboard():
    print("Launch dashboard: streamlit run src/dashboard/app.py")

def show_menu():
    print_banner()
    while True:
        print("\nMAIN MENU")
        print("-"*40)
        print("1. Initialize System")
        print("2. Update Market Data")
        print("3. Run Screening Engine")
        print("4. Run Backtest")
        print("5. Launch Dashboard")
        print("0. Exit")
        print("-"*40)
        choice = input("Select option: ").strip()
        if choice == "1":
            init_system()
        elif choice == "2":
            update_data()
        elif choice == "3":
            run_screening()
        elif choice == "4":
            run_backtest()
        elif choice == "5":
            launch_dashboard()
        elif choice == "0":
            print("Goodbye!")
            break
        else:
            print("Invalid option")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--update-data", action="store_true")
    parser.add_argument("--screen", action="store_true")
    parser.add_argument("--backtest", action="store_true")
    parser.add_argument("--dashboard", action="store_true")
    parser.add_argument("--menu", action="store_true")
    args = parser.parse_args()

    if not any(vars(args).values()):
        args.menu = True
    if args.init:
        init_system()
    if args.update_data:
        update_data()
    if args.screen:
        run_screening()
    if args.backtest:
        run_backtest()
    if args.dashboard:
        launch_dashboard()
    if args.menu:
        show_menu()

if __name__ == "__main__":
    main()
