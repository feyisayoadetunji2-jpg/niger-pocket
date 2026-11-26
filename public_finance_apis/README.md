# Comprehensive Public Finance & Fintech APIs Directory

A curated directory of public APIs covering forex, banking, macroeconomics, market news, equities, and cryptocurrency for **NaijaPocket (Niger-Pocket)**.

All corresponding environment variables are documented and configured in [`backend/.env.example`](../backend/.env.example).

---

## 1. Foreign Exchange (Forex) & Currencies

| API Name | Environment Variable | Auth Required | Description | Documentation |
| :--- | :--- | :--- | :--- | :--- |
| **ExchangeRate-API** | `EXCHANGERATE_API_KEY` | API Key | Real-time currency conversion & NGN exchange rates | [Link](https://www.exchangerate-api.com/) |
| **Fixer.io** | `FIXER_API_KEY` | API Key | Current & historical foreign exchange data | [Link](https://fixer.io/) |
| **Frankfurter** | `FRANKFURTER_API_URL` | None | Open-source ECB currency exchange reference | [Link](https://www.frankfurter.app/) |
| **Open Exchange Rates** | `OPEN_EXCHANGE_RATES_APP_ID` | API Key | Real-time global rates across 200+ currencies | [Link](https://openexchangerates.org/) |

---

## 2. Banking, Open Banking & Fintech

| API Name | Environment Variable | Auth Required | Description | Documentation |
| :--- | :--- | :--- | :--- | :--- |
| **Paystack API** | `PAYSTACK_SECRET_KEY`, `PAYSTACK_PUBLIC_KEY` | API Key | Nigerian NUBAN bank resolution & payments | [Link](https://paystack.com/docs/api/) |
| **Plaid API** | `PLAID_CLIENT_ID`, `PLAID_SECRET`, `PLAID_ENV` | API Keys / OAuth | Bank account linking & transaction feeds | [Link](https://plaid.com/docs/) |
| **Yodlee API** | `YODLEE_API_KEY` | API Key | Open banking aggregation & account feeds | [Link](https://developer.yodlee.com/) |
| **Stripe API** | `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY` | API Key | Global payment processing & billing | [Link](https://stripe.com/docs/api) |

---

## 3. Macroeconomic & Government Data

| API Name | Environment Variable | Auth Required | Description | Documentation |
| :--- | :--- | :--- | :--- | :--- |
| **FRED** | `FRED_API_KEY` | API Key | US Federal Reserve economic & inflation data | [Link](https://fred.stlouisfed.org/docs/api/fred/) |
| **World Bank Open Data** | `WORLD_BANK_API_URL` | None | Global & Nigerian economic indicators | [Link](https://datahelpdesk.worldbank.org/) |
| **IMF Data API** | `IMF_API_URL` | None | International Monetary Fund statistics | [Link](https://datahelp.imf.org/) |
| **SEC EDGAR API** | `SEC_EDGAR_USER_AGENT` | User-Agent | Corporate 10-K & 10-Q financial filings | [Link](https://www.sec.gov/edgar/sec-api-documentation) |

---

## 4. Financial News & Sentiment

| API Name | Environment Variable | Auth Required | Description | Documentation |
| :--- | :--- | :--- | :--- | :--- |
| **MarketAux** | `MARKETAUX_API_TOKEN` | API Key | Stock market news & sentiment analysis | [Link](https://www.marketaux.com/) |
| **Alpha Vantage** | `ALPHA_VANTAGE_API_KEY` | API Key | Financial market news, quotes & sentiment | [Link](https://www.alphavantage.co/) |
| **Finnhub Market News**| `FINNHUB_API_KEY` | API Key | Real-time financial press & analyst sentiment | [Link](https://finnhub.io/docs/api/market-news) |
| **NewsAPI** | `NEWS_API_KEY` | API Key | Worldwide business & financial news headlines | [Link](https://newsapi.org/) |
| **Stocknews API** | `STOCKNEWS_API_KEY` | API Key | Equities & crypto news with sentiment tags | [Link](https://stocknewsapi.com/) |

---

## 5. Stocks, Equities & Fundamental Data

| API Name | Environment Variable | Auth Required | Description | Documentation |
| :--- | :--- | :--- | :--- | :--- |
| **Yahoo Finance (yfinance)** | *(Python library)* | None | Free historical market data & stock quotes | [Link](https://github.com/ranaroussi/yfinance) |
| **FMP** | `FMP_API_KEY` | API Key | Income statements, balance sheets & DCF models | [Link](https://site.financialmodelingprep.com/) |
| **Polygon.io** | `POLYGON_API_KEY` | API Key | Equities, options, forex & crypto streaming | [Link](https://polygon.io/) |
| **IEX Cloud** | `IEX_CLOUD_API_KEY` | API Key | Institutional-grade financial quotes & metrics | [Link](https://iexcloud.io/) |
| **EOD Historical Data**| `EODHD_API_KEY` | API Key | Global fundamental data across 60+ exchanges | [Link](https://eodhd.com/) |

---

## 6. Cryptocurrency & Blockchain Data

| API Name | Environment Variable | Auth Required | Description | Documentation |
| :--- | :--- | :--- | :--- | :--- |
| **CoinGecko API** | `COINGECKO_API_KEY` | None / API Key | Crypto market pricing, market caps & volume | [Link](https://www.coingecko.com/en/api) |
| **CoinMarketCap API** | `COINMARKETCAP_API_KEY` | API Key | Comprehensive cryptocurrency market metrics | [Link](https://coinmarketcap.com/api/) |
| **Binance Public API** | `BINANCE_API_KEY`, `BINANCE_API_SECRET` | Optional / Key | Spot & futures market data, order books | [Link](https://binance-docs.github.io/apidocs/spot/en/) |
| **CryptoCompare API** | `CRYPTOCOMPARE_API_KEY` | API Key | Crypto pricing, order books & streaming feeds | [Link](https://min-api.cryptocompare.com/) |
