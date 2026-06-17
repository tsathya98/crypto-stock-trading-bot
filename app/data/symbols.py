"""Searchable NSE equity list (Nifty-100-ish) for autocomplete and discovery.

This is deliberately a curated list, not the full exchange: it powers the
Trade-page autocomplete, the quant scan, and Discover. Any ticker NOT listed
here is still tradable/chartable as long as yfinance recognises it — the list
only bounds search and the NSE-wide scans, never what the user may type.
"""

NSE_SYMBOLS: list[tuple[str, str]] = [
    ("ADANIENT", "Adani Enterprises"),
    ("ADANIGREEN", "Adani Green Energy"),
    ("ADANIPORTS", "Adani Ports & SEZ"),
    ("ADANIPOWER", "Adani Power"),
    ("AMBUJACEM", "Ambuja Cements"),
    ("APOLLOHOSP", "Apollo Hospitals Enterprise"),
    ("ASIANPAINT", "Asian Paints"),
    ("AXISBANK", "Axis Bank"),
    ("BAJAJ-AUTO", "Bajaj Auto"),
    ("BAJAJFINSV", "Bajaj Finserv"),
    ("BAJFINANCE", "Bajaj Finance"),
    ("BANKBARODA", "Bank of Baroda"),
    ("BEL", "Bharat Electronics"),
    ("BHARTIARTL", "Bharti Airtel"),
    ("BHEL", "Bharat Heavy Electricals"),
    ("BPCL", "Bharat Petroleum"),
    ("BRITANNIA", "Britannia Industries"),
    ("CANBK", "Canara Bank"),
    ("CHOLAFIN", "Cholamandalam Investment"),
    ("CIPLA", "Cipla"),
    ("COALINDIA", "Coal India"),
    ("DABUR", "Dabur India"),
    ("DIVISLAB", "Divi's Laboratories"),
    ("DLF", "DLF"),
    ("DMART", "Avenue Supermarts (DMart)"),
    ("DRREDDY", "Dr Reddy's Laboratories"),
    ("EICHERMOT", "Eicher Motors"),
    ("GAIL", "GAIL India"),
    ("GMRAIRPORT", "GMR Airports"),
    ("GODREJCP", "Godrej Consumer Products"),
    ("GRASIM", "Grasim Industries"),
    ("HAL", "Hindustan Aeronautics"),
    ("HAVELLS", "Havells India"),
    ("HCLTECH", "HCL Technologies"),
    ("HDFCBANK", "HDFC Bank"),
    ("HDFCLIFE", "HDFC Life Insurance"),
    ("HEROMOTOCO", "Hero MotoCorp"),
    ("HINDALCO", "Hindalco Industries"),
    ("HINDUNILVR", "Hindustan Unilever"),
    ("ICICIBANK", "ICICI Bank"),
    ("ICICIGI", "ICICI Lombard General Insurance"),
    ("ICICIPRULI", "ICICI Prudential Life Insurance"),
    ("INDIGO", "InterGlobe Aviation (IndiGo)"),
    ("INDUSINDBK", "IndusInd Bank"),
    ("INFY", "Infosys"),
    ("IOC", "Indian Oil Corporation"),
    ("IRCTC", "Indian Railway Catering & Tourism"),
    ("IRFC", "Indian Railway Finance Corporation"),
    ("ITC", "ITC"),
    ("JINDALSTEL", "Jindal Steel & Power"),
    ("JIOFIN", "Jio Financial Services"),
    ("JSWENERGY", "JSW Energy"),
    ("JSWSTEEL", "JSW Steel"),
    ("KOTAKBANK", "Kotak Mahindra Bank"),
    ("LICI", "Life Insurance Corporation of India"),
    ("LODHA", "Macrotech Developers (Lodha)"),
    ("LT", "Larsen & Toubro"),
    ("LTIM", "LTIMindtree"),
    ("M&M", "Mahindra & Mahindra"),
    ("MARUTI", "Maruti Suzuki India"),
    ("MOTHERSON", "Samvardhana Motherson"),
    ("NAUKRI", "Info Edge (Naukri)"),
    ("NESTLEIND", "Nestle India"),
    ("NHPC", "NHPC"),
    ("NTPC", "NTPC"),
    ("ONGC", "Oil & Natural Gas Corporation"),
    ("PAYTM", "One97 Communications (Paytm)"),
    ("PFC", "Power Finance Corporation"),
    ("PIDILITIND", "Pidilite Industries"),
    ("PNB", "Punjab National Bank"),
    ("POLICYBZR", "PB Fintech (Policybazaar)"),
    ("POWERGRID", "Power Grid Corporation"),
    ("RECLTD", "REC"),
    ("RELIANCE", "Reliance Industries"),
    ("SBICARD", "SBI Cards & Payment Services"),
    ("SBILIFE", "SBI Life Insurance"),
    ("SBIN", "State Bank of India"),
    ("SHREECEM", "Shree Cement"),
    ("SHRIRAMFIN", "Shriram Finance"),
    ("SIEMENS", "Siemens"),
    ("SUNPHARMA", "Sun Pharmaceutical Industries"),
    ("TATACONSUM", "Tata Consumer Products"),
    ("TATAMOTORS", "Tata Motors"),
    ("TATAPOWER", "Tata Power"),
    ("TATASTEEL", "Tata Steel"),
    ("TCS", "Tata Consultancy Services"),
    ("TECHM", "Tech Mahindra"),
    ("TITAN", "Titan Company"),
    ("TORNTPHARM", "Torrent Pharmaceuticals"),
    ("TRENT", "Trent"),
    ("TVSMOTOR", "TVS Motor Company"),
    ("ULTRACEMCO", "UltraTech Cement"),
    ("UNIONBANK", "Union Bank of India"),
    ("UPL", "UPL"),
    ("VBL", "Varun Beverages"),
    ("VEDL", "Vedanta"),
    ("WIPRO", "Wipro"),
    ("ZOMATO", "Zomato"),
    ("ZYDUSLIFE", "Zydus Lifesciences"),
]


def search_symbols(q: str, limit: int = 10) -> list[dict]:
    """Rank the NSE list against a query: symbol prefix > substring > name.

    Args:
        q: Ticker or company-name fragment (case-insensitive).
        limit: Maximum matches to return.

    Returns:
        List of {"symbol", "name"} dicts, best matches first.
    """
    query = q.strip().upper()
    if not query:
        return []
    ranked: list[tuple[int, str, dict]] = []
    for symbol, name in NSE_SYMBOLS:
        name_upper = name.upper()
        if symbol.startswith(query):
            rank = 0
        elif query in symbol:
            rank = 1
        elif name_upper.startswith(query):
            rank = 2
        elif query in name_upper:
            rank = 3
        else:
            continue
        ranked.append((rank, symbol, {"symbol": symbol, "name": name}))
    ranked.sort(key=lambda r: (r[0], len(r[1]), r[1]))
    return [item for _, _, item in ranked[:limit]]
