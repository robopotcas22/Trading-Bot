import threading
import time
from tkinter import BOTH, END, LEFT, RIGHT, StringVar, Tk, Button, Frame, Label, Listbox, Scrollbar, Text

from trading_bot import TradingBot

class TradingBotGUI:
    def __init__(self, root, test_mode=False):
        self.root = root
        self.root.title("Trading Bot Binance" + (" (TEST MODE)" if test_mode else ""))
        self.bot = TradingBot(test_mode=test_mode)
        self.running = False
        self.thread = None

        self.status_var = StringVar(value="Inactivo")
        self.symbol_var = StringVar(value="-")
        self.orders_var = StringVar(value="0/10")
        self.precision_var = StringVar(value="0.0%")
        self.risk_var = StringVar(value="0.00")
        self.leverage_var = StringVar(value="3x")

        self._build_ui()
        self._update_status_ui()

    def _build_ui(self):
        top_frame = Frame(self.root)
        top_frame.pack(fill=BOTH, padx=8, pady=8)

        Label(top_frame, text="Estado:").pack(anchor="w")
        Label(top_frame, textvariable=self.status_var, fg="blue").pack(anchor="w")
        Label(top_frame, text="Símbolo seleccionado:").pack(anchor="w")
        Label(top_frame, textvariable=self.symbol_var).pack(anchor="w")

        info_frame = Frame(self.root)
        info_frame.pack(fill=BOTH, padx=8, pady=4)
        Label(info_frame, text="Órdenes hoy:").grid(row=0, column=0, sticky="w")
        Label(info_frame, textvariable=self.orders_var).grid(row=0, column=1, sticky="w")
        Label(info_frame, text="Precisión:").grid(row=1, column=0, sticky="w")
        Label(info_frame, textvariable=self.precision_var).grid(row=1, column=1, sticky="w")
        Label(info_frame, text="Risk factor:").grid(row=2, column=0, sticky="w")
        Label(info_frame, textvariable=self.risk_var).grid(row=2, column=1, sticky="w")
        Label(info_frame, text="Apalancamiento:").grid(row=3, column=0, sticky="w")
        Label(info_frame, textvariable=self.leverage_var).grid(row=3, column=1, sticky="w")

        button_frame = Frame(self.root)
        button_frame.pack(fill=BOTH, padx=8, pady=8)
        Button(button_frame, text="Iniciar bot", command=self.start).pack(side=LEFT, padx=4)
        Button(button_frame, text="Detener bot", command=self.stop).pack(side=LEFT, padx=4)
        Button(button_frame, text="Analizar ahora", command=self.run_once).pack(side=LEFT, padx=4)
        Button(button_frame, text="Transferir USDT", command=self._move_funds).pack(side=LEFT, padx=4)

        log_frame = Frame(self.root)
        log_frame.pack(fill=BOTH, expand=True, padx=8, pady=8)
        Label(log_frame, text="Registro de operaciones:").pack(anchor="w")
        self.log_text = Text(log_frame, height=12, wrap="word")
        self.log_text.pack(fill=BOTH, expand=True, side=LEFT)
        scrollbar = Scrollbar(log_frame, command=self.log_text.yview)
        scrollbar.pack(side=RIGHT, fill="y")
        self.log_text.config(yscrollcommand=scrollbar.set)

        self.trades_list = Listbox(self.root, height=8)
        self.trades_list.pack(fill=BOTH, padx=8, pady=4)

    def _update_status_ui(self):
        status = self.bot.get_status()
        self.orders_var.set(f"{status['orders_today']}/{self.bot.max_orders_per_day}")
        self.precision_var.set(f"{status['precision']} %")
        self.risk_var.set(str(status['risk_factor']))
        self.leverage_var.set(f"{status['leverage']}x")
        self.root.after(5000, self._update_status_ui)

    def _append_log(self, message):
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        self.log_text.insert(END, f"[{timestamp}] {message}\n")
        self.log_text.see(END)

    def _refresh_trade_list(self):
        self.trades_list.delete(0, END)
        for trade in self.bot.get_recent_trades(10):
            self.trades_list.insert(END, f"{trade['timestamp']} {trade['symbol']} {trade['side']} {trade['quantity']:.6f} @ {trade['price']:.2f}")

    def start(self):
        if self.running:
            return
        self.running = True
        self.status_var.set("Activo")
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()
        self._append_log("Bot iniciado.")

    def stop(self):
        self.running = False
        self.status_var.set("Detenido")
        self._append_log("Bot detenido.")

    def _move_funds(self):
        result = self.bot.move_between_wallets(amount=20.0, transfer_type=1)
        self._append_log(f"Transferencia ejecutada: {result}")

    def run_once(self):
        self._append_log("Ejecutando un ciclo de análisis manual...")
        result = self.bot.analyze_and_step()
        if result:
            self.symbol_var.set(result["symbol"])
            self._append_log(f"Orden: {result['side']} {result['quantity']:.6f} de {result['symbol']} a {result['price']}")
        else:
            self._append_log("No se ejecutó ninguna orden en este ciclo.")
        self._refresh_trade_list()

    def _run_loop(self):
        while self.running:
            try:
                symbol, score = self.bot.select_candidate_symbol()
                if symbol:
                    self.symbol_var.set(symbol)
                    self._append_log(f"Símbolo candidato: {symbol} (score {score:.2f})")
                record = self.bot.analyze_and_step()
                if record:
                    self._append_log(f"Orden ejecutada: {record['side']} {record['quantity']:.6f} {record['symbol']} @ {record['price']:.2f} (lev {record['leverage']}x)")
                else:
                    self._append_log("No hubo señal de trading en esta ventana.")
                self._refresh_trade_list()
            except Exception as exc:
                self._append_log(f"Error en ciclo de bot: {exc}")
            time.sleep(3600)
