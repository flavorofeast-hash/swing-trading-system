import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import logging
import re
from SmartApi import SmartConnect
from logzero import logger as _smartapi_sdk_logger
import pyotp
import pandas as pd
from datetime import datetime, timedelta
from src.utils.logger import get_logger
from config.settings import API_KEYS, validate_credentials

logger = get_logger("angel_one")

# ---------------------------------------------------------------------
# The SmartApi SDK writes its own logs via a separate global logger
# (logzero, not this project's src/utils/logger.py) to logs/<date>/app.log
# on every SmartConnect() construction, and its error-path log calls
# include the full request -- headers (X-PrivateKey) and body
# (clientcode, password, totp) -- verbatim. This filter redacts known
# secret-bearing fields/values before any handler writes them to disk,
# so this cannot leak a credential again regardless of what value is
# rotated in. Attached once, at import time, to the SDK's logger itself
# so it covers every handler that logger ever accumulates.
# ---------------------------------------------------------------------
class _SecretRedactingFilter(logging.Filter):
    _FIELD_PATTERN = re.compile(
        r"(password|totp|X-PrivateKey|clientcode)(['\"]?\s*[:=]\s*['\"]?)([^'\",}\s]+)",
        re.IGNORECASE,
    )

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            return True
        redacted = self._FIELD_PATTERN.sub(r"\1\2***REDACTED***", msg)
        for secret in (
            API_KEYS.get("angel_one_api_key"),
            API_KEYS.get("angel_one_password"),
            API_KEYS.get("angel_one_totp"),
        ):
            if secret:
                redacted = redacted.replace(secret, "***REDACTED***")
        if redacted != msg:
            record.msg = redacted
            record.args = ()
        return True


if not any(isinstance(f, _SecretRedactingFilter) for f in _smartapi_sdk_logger.filters):
    _smartapi_sdk_logger.addFilter(_SecretRedactingFilter())


class AngelOneClient:
    def __init__(self):
        self.api_key = API_KEYS["angel_one_api_key"]
        self.client_id = API_KEYS["angel_one_client_id"]
        self.password = API_KEYS["angel_one_password"]
        self.totp_secret = API_KEYS["angel_one_totp"]
        self.smart_api = None
        self.auth_token = None
        self.refresh_token = None
        self.feed_token = None

    def login(self) -> bool:
        problems = validate_credentials(require=[
            "ANGEL_ONE_API_KEY", "ANGEL_ONE_CLIENT_ID",
            "ANGEL_ONE_PASSWORD", "ANGEL_ONE_TOTP",
        ])
        if problems:
            for p in problems:
                logger.error(f"Credential check failed: {p}")
            return False
        try:
            self.smart_api = SmartConnect(api_key=self.api_key)
            totp = pyotp.TOTP(self.totp_secret).now()
            session = self.smart_api.generateSession(self.client_id, self.password, totp)
            if session.get('status') and session.get('data'):
                self.auth_token = session['data']['jwtToken']
                self.refresh_token = session['data']['refreshToken']
                self.feed_token = session['data']['feedToken']
                logger.info('Angel One login successful')
                return True
            else:
                logger.error('Login failed')
                return False
        except Exception as e:
            logger.error(f'Login error: {e}')
            return False
    def get_historical_data(self, symbol_token, exchange='NSE', interval='ONE_DAY', from_date=None, to_date=None):
        try:
            if not self.smart_api:
                if not self.login():
                    return pd.DataFrame()
            if from_date is None:
                from_date = (datetime.now() - timedelta(days=500)).strftime('%Y-%m-%d %H:%M')
            if to_date is None:
                to_date = datetime.now().strftime('%Y-%m-%d %H:%M')
            params = {
                'exchange': exchange,
                'symboltoken': symbol_token,
                'interval': interval,
                'fromdate': from_date,
                'todate': to_date
            }
            response = self.smart_api.getCandleData(params)
            if response and isinstance(response, dict):
                data = response.get('data', [])
                if data and len(data) > 0:
                    df = pd.DataFrame(data, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
                    df['timestamp'] = pd.to_datetime(df['timestamp'])
                    df['date'] = df['timestamp'].dt.date
                    df = df.sort_values('timestamp')
                    df['symbol'] = symbol_token
                    logger.info(f'Fetched {len(df)} candles')
                    return df
            logger.warning('No data returned')
            return pd.DataFrame()
        except Exception as e:
            logger.error(f'Error: {e}')
            return pd.DataFrame()
    def get_ltp(self, symbol_token, exchange='NSE'):
        try:
            if not self.smart_api:
                if not self.login():
                    return 0.0
            response = self.smart_api.ltpData(exchange, symbol_token, symbol_token)
            if response and response.get('data'):
                return float(response['data']['ltp'])
            return 0.0
        except Exception as e:
            logger.error(f'LTP error: {e}')
            return 0.0

    def place_order(self, symbol, token, transaction_type, quantity, price=0, order_type='MARKET', product_type='CARRYFORWARD'):
        try:
            if not self.smart_api:
                if not self.login():
                    return {'status': 'FAILED', 'error': 'Not logged in'}
            order_params = {
                'variety': 'NORMAL',
                'tradingsymbol': symbol,
                'symboltoken': token,
                'transactiontype': transaction_type,
                'exchange': 'NSE',
                'ordertype': order_type,
                'producttype': product_type,
                'duration': 'DAY',
                'price': price if order_type == 'LIMIT' else 0,
                'squareoff': '0',
                'stoploss': '0',
                'quantity': str(quantity)
            }
            response = self.smart_api.placeOrder(order_params)
            logger.info(f'Order placed: {response}')
            return response
        except Exception as e:
            logger.error(f'Order failed: {e}')
            return {'status': 'FAILED', 'error': str(e)}

    def get_positions(self):
        try:
            if not self.smart_api:
                if not self.login():
                    return []
            response = self.smart_api.position()
            return response.get('data', []) if response else []
        except Exception as e:
            logger.error(f'Positions error: {e}')
            return []

    def get_holdings(self):
        try:
            if not self.smart_api:
                if not self.login():
                    return []
            response = self.smart_api.holding()
            return response.get('data', []) if response else []
        except Exception as e:
            logger.error(f'Holdings error: {e}')
            return []
