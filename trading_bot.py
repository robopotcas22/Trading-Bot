import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import requests
from binance.client import Client
from binance.enums import SIDE_BUY, SIDE_SELL

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

STATE_FILE = "trade_state.json"

SYMBOLS = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "ADAUSDT", "XRPUSDT"]
COINGECKO_IDS = {
    "BTCUSDT": "bitcoin",
    "ETHUSDT": "ethereum",
    "BNBUSDT": "binancecoin",
    "SOLUSDT": "solana",
    "ADAUSDT": "cardano",
    "XRPUSDT": "ripple",
}

class TradingBot:
    def __init__(self, test_mode=False):
        self.test_mode = test_mode
        self.api_key = os.getenv("BINANCE_API_KEY")
        self.api_secret = os.getenv("BINANCE_API_SECRET")
        if not self.api_key or not self.api_secret:
            raise RuntimeError("Define BINANCE_API_KEY y BINANCE_API_SECRET como variables de entorno.")

        if self.test_mode:
            self.client = Client(self.api_key, self.api_secret, testnet=True)
            logging.info("Modo TESTNET activado - No se ejecutarán órdenes reales.")
        else:
            self.client = Client(self.api_key, self.api_secret)
            logging.info("Modo REAL activado - Se ejecutarán órdenes reales.")
        self.max_leverage = 5
        self.max_orders_per_day = 10
        self.min_balance_usdt = 20.0
        self.state = self._load_state()
        self.lock = threading.Lock()
        self._ensure_daily_reset()

    def _load_state(self):
        if os.path.exists(STATE_FILE):
            try:
                with open(STATE_FILE, "r", encoding="utf-8") as f:
                    state = json.load(f)
            except Exception:
                state = {}
        else:
            state = {}

        default = {
            "last_reset_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "orders_today": 0,
            "trades": [],
            "win_count": 0,
            "loss_count": 0,
            "precision": 0.0,
            "learning": {
                "risk_factor": 0.15,
                "leverage": 3,
                "entry_threshold": 0.35,
                "exit_threshold": 0.35,
            },
        }
        for key, value in default.items():
            state.setdefault(key, value)

        return state

    def _save_state(self):
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=2, ensure_ascii=False)

    def _ensure_daily_reset(self):
        today = datetime.utcnow().strftime("%Y-%m-%d")
        if self.state["last_reset_date"] != today:
            logging.info("Reiniciando contador diario de órdenes.")
            self.state["last_reset_date"] = today
            self.state["orders_today"] = 0
            self._save_state()

    def _get_usdt_balance(self):
        balances = self.client.futures_account_balance()
        for item in balances:
            if item["asset"] == "USDT":
                return float(item["availableBalance"])
        return 0.0

    def _fetch_binance_klines(self, symbol, interval="1h", limit=100):
        raw = self.client.futures_klines(symbol=symbol, interval=interval, limit=limit)
        df = pd.DataFrame(raw, columns=[
            "open_time", "open", "high", "low", "close", "volume", "close_time",
            "quote_asset_volume", "trades", "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore",
        ])
        df["close"] = df["close"].astype(float)
        df["open"] = df["open"].astype(float)
        df["high"] = df["high"].astype(float)
        df["low"] = df["low"].astype(float)
        df["volume"] = df["volume"].astype(float)
        df["open_time"] = pd.to_datetime(df["open_time"], unit="ms")
        return df

    def _fetch_coingecko_trend(self, symbol):
        asset_id = COINGECKO_IDS.get(symbol)
        if not asset_id:
            return None
        try:
            url = f"https://api.coingecko.com/api/v3/coins/{asset_id}/market_chart"
            params = {"vs_currency": "usd", "days": 2, "interval": "hourly"}
            response = requests.get(url, params=params, timeout=15)
            response.raise_for_status()
            data = response.json()
            prices = data.get("prices", [])
            if not prices:
                return None
            diff = prices[-1][1] - prices[0][1]
            return diff / prices[0][1]
        except requests.RequestException:
            return None

    def _compute_indicators(self, df):
        df = df.copy()
        df["ema_short"] = df["close"].ewm(span=12, adjust=False).mean()
        df["ema_long"] = df["close"].ewm(span=26, adjust=False).mean()
        delta = df["close"].diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)
        avg_gain = gain.rolling(window=14, min_periods=14).mean()
        avg_loss = loss.rolling(window=14, min_periods=14).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        df["rsi"] = 100 - (100 / (1 + rs))
        df["momentum"] = (df["close"] - df["close"].shift(4)) / df["close"].shift(4)
        return df.tail(20)

    def _score_symbol(self, symbol):
        try:
            df_1h = self._fetch_binance_klines(symbol, interval="1h", limit=48)
            df_4h = self._fetch_binance_klines(symbol, interval="4h", limit=30)
        except Exception as exc:
            logging.warning("Error obteniendo datos para %s: %s", symbol, exc)
            return None

        indicators_1h = self._compute_indicators(df_1h)
        indicators_4h = self._compute_indicators(df_4h)
        latest_1h = indicators_1h.iloc[-1]
        latest_4h = indicators_4h.iloc[-1]
        trend = self._fetch_coingecko_trend(symbol) or 0.0

        score = 0.0
        score += (latest_1h["ema_short"] - latest_1h["ema_long"]) * 10
        score += (latest_4h["ema_short"] - latest_4h["ema_long"]) * 7
        score += max(0, 50 - abs(latest_1h["rsi"] - 50)) * 0.1
        score += trend * 20
        score += latest_1h["momentum"] * 50
        return score

    def select_candidate_symbol(self):
        best_score = -999
        best_symbol = None
        for symbol in SYMBOLS:
            score = self._score_symbol(symbol)
            if score is None:
                continue
            if score > best_score:
                best_score = score
                best_symbol = symbol
        return best_symbol, best_score

    def _risk_adjusted_size(self, symbol):
        balance = self._get_usdt_balance()
        if balance < self.min_balance_usdt:
            return 0.0
        risk_factor = self.state["learning"]["risk_factor"]
        quantity_usdt = max(10.0, balance * risk_factor)
        price = float(self.client.futures_symbol_ticker(symbol=symbol)["price"])
        qty = quantity_usdt / price
        step = self._symbol_step_size(symbol)
        return self._floor_to_step(qty, step)

    def _symbol_step_size(self, symbol):
        info = self.client.futures_exchange_info()
        for s in info["symbols"]:
            if s["symbol"] == symbol:
                for f in s["filters"]:
                    if f["filterType"] == "LOT_SIZE":
                        return float(f["stepSize"])
        return 0.000001

    def _floor_to_step(self, qty, step):
        return float(np.floor(qty / step) * step)

    def adjust_learning(self, pnl):
        learning = self.state["learning"]
        if pnl is None:
            return
        if pnl < 0:
            learning["risk_factor"] = max(0.05, learning["risk_factor"] * 0.85)
            learning["leverage"] = max(1, learning["leverage"] - 1)
            learning["entry_threshold"] = max(0.15, learning["entry_threshold"] * 0.9)
            learning["exit_threshold"] = max(0.15, learning["exit_threshold"] * 0.9)
            self.state["loss_count"] += 1
            logging.info("Pérdida detectada. Ajustando perfil para reducir riesgo.")
        else:
            learning["risk_factor"] = min(0.35, learning["risk_factor"] * 1.05)
            learning["leverage"] = min(self.max_leverage, learning["leverage"] + 1)
            learning["entry_threshold"] = min(0.6, learning["entry_threshold"] * 1.05)
            learning["exit_threshold"] = min(0.6, learning["exit_threshold"] * 1.05)
            self.state["win_count"] += 1
            logging.info("Ganancia detectada. Ajustando perfil para aprovechar señales más fuertes.")

        total = self.state["win_count"] + self.state["loss_count"]
        self.state["precision"] = float(self.state["win_count"] / total) if total > 0 else 0.0
        self._save_state()

    def can_place_order(self):
        self._ensure_daily_reset()
        return self.state["orders_today"] < self.max_orders_per_day

    def _track_order(self, record):
        self.state["orders_today"] += 1
        self.state["trades"].append(record)
        if len(self.state["trades"]) > 100:
            self.state["trades"] = self.state["trades"][-100:]
        self._save_state()

    def execute_trade(self, symbol, side):
        with self.lock:
            if not self.can_place_order():
                logging.warning("Se alcanzó el máximo de órdenes diarias.")
                return None

            leverage = min(self.max_leverage, max(1, int(self.state["learning"]["leverage"])))
            if not self.test_mode:
                self.client.futures_change_leverage(symbol=symbol, leverage=leverage)
            qty = self._risk_adjusted_size(symbol)
            if qty <= 0:
                logging.warning("Capital insuficiente para abrir posición.")
                return None

            if self.test_mode:
                # Simular orden en testnet
                order = {
                    "symbol": symbol,
                    "side": side,
                    "type": "MARKET",
                    "quantity": qty,
                    "avgPrice": float(self.client.futures_symbol_ticker(symbol=symbol)["price"]),
                    "status": "FILLED"
                }
                logging.info("Orden SIMULADA ejecutada: %s", order)
            else:
                # Orden real
                order = None
                try:
                    if side == "BUY":
                        order = self.client.futures_create_order(symbol=symbol, side=SIDE_BUY, type="MARKET", quantity=qty)
                    elif side == "SELL":
                        order = self.client.futures_create_order(symbol=symbol, side=SIDE_SELL, type="MARKET", quantity=qty)
                except Exception as exc:
                    logging.error("Error ejecutando orden: %s", exc)
                    return None

            record = {
                "timestamp": datetime.utcnow().isoformat(),
                "symbol": symbol,
                "side": side,
                "quantity": qty,
                "price": float(order["avgPrice"] if "avgPrice" in order else order.get("fills", [{}])[0].get("price", 0)),
                "leverage": leverage,
            }
            self._track_order(record)
            logging.info("Orden ejecutada: %s", record)
            return record

    def evaluate_position(self, symbol):
        try:
            positions = self.client.futures_account_balance()  # to keep request count low
            ticker = self.client.futures_symbol_ticker(symbol=symbol)
            price = float(ticker["price"])
            return price
        except Exception:
            return None

    def analyze_and_step(self):
        if not self.can_place_order():
            logging.info("Máximo de operaciones diario alcanzado. No operar de momento.")
            return None

        symbol, score = self.select_candidate_symbol()
        if not symbol:
            logging.warning("No se encontró un candidato válido.")
            return None

        df_1h = self._fetch_binance_klines(symbol, interval="1h", limit=40)
        data = self._compute_indicators(df_1h).iloc[-1]
        if data["ema_short"] > data["ema_long"] and data["rsi"] < 70 and data["momentum"] > self.state["learning"]["entry_threshold"]:
            return self.execute_trade(symbol, "BUY")
        if data["ema_short"] < data["ema_long"] and data["rsi"] > 30 and data["momentum"] < -self.state["learning"]["exit_threshold"]:
            return self.execute_trade(symbol, "SELL")

        logging.info("No hay señal clara en este ciclo para %s.", symbol)
        return None

    def move_between_wallets(self, asset="USDT", amount=10.0, transfer_type=1):
        try:
            result = self.client.futures_account_transfer(asset=asset, amount=str(amount), type=transfer_type)
            logging.info("Transferencia de wallet realizada: %s", result)
            return result
        except Exception as exc:
            logging.error("Error en transferencia de wallet: %s", exc)
            return None

    def get_status(self):
        self._ensure_daily_reset()
        return {
            "orders_today": self.state["orders_today"],
            "precision": round(self.state["precision"] * 100, 2),
            "risk_factor": round(self.state["learning"]["risk_factor"], 3),
            "leverage": self.state["learning"]["leverage"],
            "entry_threshold": round(self.state["learning"]["entry_threshold"], 3),
            "exit_threshold": round(self.state["learning"]["exit_threshold"], 3),
        }

    def get_recent_trades(self, max_items=10):
        return list(reversed(self.state["trades"][-max_items:]))
