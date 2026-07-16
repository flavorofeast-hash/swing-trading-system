import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from src.data.angel_one_client import AngelOneClient

client = AngelOneClient()
print("Logging in...")
success = client.login()
print("Login:", "SUCCESS" if success else "FAILED")

if success:
    print("\nFetching RELIANCE data...")
    df = client.get_historical_data("2885")
    print("Got", len(df), "rows")
    if not df.empty:
        print(df.tail())
    else:
        print("No data returned")
else:
    print("Cannot proceed without login")