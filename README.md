# Trading Bot para Binance

Este proyecto provee un bot de trading en Python que opera sobre criptomonedas en Binance con las siguientes características:

- Solo invierte en criptomonedas.
- Utiliza apalancamiento máximo x5 en futuros.
- Aprende de resultados negativos y ajusta su perfil de riesgo.
- Analiza datos de Binance y CoinGecko para buscar oportunidades.
- Tiene una interfaz gráfica simple para ver operaciones y métricas.
- Limita a máximo 10 operaciones por día.
- Opera en un rango de 1 a 4 horas.

## Requisitos

- Python 3.10+ recomendado.
- Binance API Key y Secret.

## Instalación

1. Crear un entorno virtual:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

2. Instalar dependencias:

```powershell
pip install -r requirements.txt
```

3. Definir variables de entorno:

```powershell
$env:BINANCE_API_KEY = "tu_api_key"
$env:BINANCE_API_SECRET = "tu_api_secret"
```

## Uso

### Modo Test (Recomendado para probar)
Para probar sin riesgos, usa el testnet de Binance:

1. Obtén claves de testnet en: https://testnet.binance.vision/
2. Define las variables:
```powershell
$env:BINANCE_API_KEY = "tu_clave_testnet"
$env:BINANCE_API_SECRET = "tu_secreto_testnet"
```
3. Ejecuta en modo test:
```powershell
python main.py --test
```

### Modo Real (Con capital real)
```powershell
python main.py
```

## Notas

- El bot usa órdenes de mercado y gestiona límites diarios para reducir riesgo.
- En modo test, no se ejecutan órdenes reales, solo simula.
- Debes revisar las configuraciones y riesgos antes de usarlo con capital real.
- Si necesitas más integraciones con TradingView o CoinMarketCap, el código puede ampliarse.
