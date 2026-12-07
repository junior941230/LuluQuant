from FinMind.data import DataLoader
import json
import datetime
from backEnd.strategyTemplate import TradeRecorder
import backtrader as bt
import pandas as pd
import os
import textwrap
import importlib
import sys
import requests
import io
from pathlib import Path


CACHE_DIR = Path("cache")
STRATEGY_DIR = Path("strategy")


def saveSettingFile(content):
    """將設定內容儲存到 setting.json 檔案"""
    with open("setting.json", "w+", encoding="utf-8") as f:
        json.dump(content, f)


def loadSettingFile():
    """從 setting.json 載入設定，若檔案不存在則返回空字典"""
    if os.path.exists("setting.json"):
        with open("setting.json", "r", encoding="utf-8") as f:
            content = json.load(f)
        return content
    else:
        return {}


def findAllStrategys():
    """列出 strategy 資料夾下所有的 Python 檔案"""
    if not STRATEGY_DIR.exists():
        return []
    return [
        entry.name
        for entry in STRATEGY_DIR.iterdir()
        if entry.is_file() and entry.suffix == ".py"
    ]


def loadStrategysFile(filePath):
    """讀取指定的策略檔案內容"""
    targetPath = STRATEGY_DIR / filePath
    with open(targetPath, "r", encoding="utf-8") as f:
        fileContent = f.read()
    return fileContent


def saveStrategysFile(filePath, content):
    """將策略內容寫入指定的檔案"""
    targetPath = STRATEGY_DIR / filePath
    with open(targetPath, "w+", encoding="utf-8") as f:
        f.write(content)


def generateFullCode(targetFileName):
    """
    根據模板和注入的程式碼生成完整的策略程式碼
    處理縮排問題，確保注入的程式碼與模板對齐
    """
    templatePath = "backEnd/strategyTemplate.py"
    injectPath = os.path.join("strategy", targetFileName)
    separator = "# insertCode"

    # 1. 讀取模板
    with open(templatePath, "r", encoding="utf-8") as f:
        templateContent = f.read()

    if separator not in templateContent:
        raise ValueError(f"在 {templatePath} 中找不到 {separator}")

    # 偵測標記行的縮排層級（這一步很重要！）
    lines = templateContent.splitlines()
    indent_prefix = ""
    for line in lines:
        if separator in line:
            # 抓取該行在 separator 出現前的空白部分
            indent_prefix = line[:line.find(separator)]
            break

    # 2. 讀取注入內容
    if not os.path.exists(injectPath):
        print(f"錯誤：找不到檔案 {injectPath}")
        return None

    with open(injectPath, "r", encoding="utf-8") as f:
        injectCode = f.read()

    # --- 核心修復步驟 ---
    # A. 先將注入內容裡的 Tab 全部轉為 4 個空格
    injectCode = injectCode.replace("\t", "    ")

    # B. 移除原本可能不對的縮排 (dedent)
    injectCode = textwrap.dedent(injectCode)

    # C. 根據模板標記所在的縮排，重新進行縮排 (使用偵測到的 indent_prefix)
    tabbedCode = textwrap.indent(injectCode, indent_prefix)
    # -------------------

    # 3. 組合程式碼
    # 用取代的方式，把 "# insertCode" 直接換成處理好的代碼
    fullCode = templateContent.replace(separator, tabbedCode)

    # 4. 寫入檔案
    with open("strategy/run.py", "w", encoding="utf-8") as f:
        f.write(fullCode)

    print("成功生成 run.py，縮排已自動對齊。")


def runStrategy(ApiHandle, filePath):
    """執行指定的策略檔案"""
    generateFullCode(filePath)


def FinMindDataToBacktrader(rawDf):
    """將 FinMind API 返回的資料轉換為 Backtrader 可用的格式"""
    stockData = rawDf.rename(columns={
        "max": "high",
        "min": "low",
        "Trading_Volume": "volume"
    })
    # 將 date 欄位轉換為時間物件，並設定為 Index
    stockData["date"] = pd.to_datetime(stockData["date"])
    stockData = stockData.set_index("date")
    # 剔除不必要的欄位 (如 stock_id, Trading_money 等)，只保留開高低收與成交量
    # 並確保資料型態為浮點數，避免 Backtrader 運算報錯
    columnsToKeep = ["open", "high", "low", "close", "volume"]
    cleanData = stockData[columnsToKeep].astype(float)
    return bt.feeds.PandasData(dataname=cleanData)


def TransformPrice(df, period):
    """
    將日線資料轉換為週線或月線資料
    參數 period: "W" 表週線，"M" 表月線
    """
    df['date'] = pd.to_datetime(df['date'])
    df = df.set_index('date')
    # 3. 轉換為每週資料 (Weekly)
    # 我們對不同欄位採用不同的計算方式
    if period == "W":
        df = df.resample('W').agg({
            'stock_id': 'first',             # 股票代碼維持不變
            'Trading_Volume': 'sum',         # 成交量加總
            'Trading_money': 'sum',          # 成交金額加總
            'open': 'first',                  # 開盤價取該週的第一個交易日
            'max': 'max',         # 週最高價：該週最大值
            'min': 'min',         # 週最低價：該週最小值
            'close': 'last',      # 週收盤價：該週最後一筆
            'spread': 'sum',      # 漲跌：通常週漲跌是週收盤減掉前週收盤，這裡暫用加總
            'Trading_turnover': 'sum'  # 成交筆數：總和
        })
    elif period == "M":
        # 4. 轉換為每月資料 (Monthly)
        df = df.resample('ME').agg({
            'stock_id': 'first',
            'Trading_Volume': 'sum',
            'Trading_money': 'sum',
            'open': 'first',
            'max': 'max',         # 週最高價：該週最大值
            'min': 'min',         # 週最低價：該週最小值
            'close': 'last',      # 週收盤價：該週最後一筆
            'spread': 'sum',      # 漲跌：通常週漲跌是週收盤減掉前週收盤，這裡暫用加總
            'Trading_turnover': 'sum'  # 成交筆數：總和
        })

    return df.reset_index()


def getRsRating():
    print(f"正在取得RS 評級資料...")
    CACHE_DIR.mkdir(exist_ok=True)
    date = datetime.datetime.today().strftime("%Y-%m-%d")
    filePath = CACHE_DIR / f"{date}_RSRating.pkl"
    if filePath.exists():
        print("當日以查詢")
        df = pd.read_pickle(filePath)
        df['date'] = pd.to_datetime(df['date'], errors='coerce')
        return df

    response = requests.get("http://api.9tsai.xyz/rsRating", timeout=15)
    response.raise_for_status()
    df = pd.read_pickle(io.BytesIO(response.content))
    pd.to_pickle(df, filePath)
    df['date'] = pd.to_datetime(df['date'], errors='coerce')
    return df


class FinMindApi:
    """處理 FinMind API 的初始化和資料取得，包含快取機制"""

    def __init__(self):
        # 嘗試從 token.json 載入 API 令牌
        try:
            with open('token.json', 'r') as f:
                tokenInfo = json.load(f)
                apiToken = tokenInfo.get('token', '')
        except FileNotFoundError:
            apiToken = ""

        self.api = DataLoader()
        if apiToken:
            self.api.login_by_token(api_token=apiToken)
        self.apiUsageCheck()
        print("FinMind API 初始化完成")
        print(f"目前 API 使用量: {self.api.api_usage}/{self.api.api_usage_limit}")
        self.latestTradingDay = None
        self.cacheDir = CACHE_DIR
        self.cacheDir.mkdir(exist_ok=True)

    def apiUsageCheck(self):
        """檢查 API 使用量，若超過 90% 則發出警告"""
        if (self.api.api_usage >= self.api.api_usage_limit * 0.9):
            print("API 次數已達90%，請注意使用量！")

    def getData(self, stockId, startDate, endDate):
        """
        取得股票資料，優先從快取中查詢
        若無快取則從 API 取得並儲存到本地快取
        """
        cachedData = self.findCacheData(stockId, startDate, endDate)
        if cachedData is not None:
            return cachedData
        rawDf = self.api.taiwan_stock_daily_adj(
            stock_id=stockId,
            start_date=startDate,
            end_date=endDate
        )
        rawDf.to_pickle(self.cacheDir / f"{stockId}_{startDate}_{endDate}.pkl")
        return rawDf

    def findCacheData(self, stockId, startDate, endDate):
        """
        在快取資料夾中搜尋符合條件的資料
        快取資料的日期範圍必須涵蓋使用者要求的日期範圍
        """
        requestStart = pd.to_datetime(startDate)
        requestEnd = pd.to_datetime(endDate)

        for cachePath in self.cacheDir.glob(f"{stockId}_*_*.pkl"):
            parts = cachePath.stem.split("_")
            if len(parts) < 3:
                continue

            cacheStart = pd.to_datetime(parts[1], errors='coerce')
            cacheEnd = pd.to_datetime(parts[2], errors='coerce')
            if pd.isna(cacheStart) or pd.isna(cacheEnd):
                continue

            # 檔案的日期範圍包含了使用者要求的日期範圍，才算找到快取資料
            if cacheStart <= requestStart and requestEnd <= cacheEnd:
                cachedData = pd.read_pickle(cachePath)
                print("找到快取資料，直接使用")
                # 轉換 date 欄位為 datetime 格式，才能使用 between 方法過濾日期範圍
                cachedData['date'] = pd.to_datetime(
                    cachedData['date'], errors='coerce')
                filteredDf = cachedData[cachedData['date'].between(
                    requestStart, requestEnd)]
                return filteredDf

        print("沒有找到快取資料，將從 API 取得")
        return None

    def getAllTaiwanStockInfo(self):
        """取得所有台灣股票資訊，每日快取一次"""
        date = datetime.datetime.today().strftime("%Y-%m-%d")
        filePath = self.cacheDir / f"{date}_TaiwanInfo.pkl"
        if filePath.exists():
            print("當日以查詢")
            df = pd.read_pickle(filePath)
            return df

        df = self.api.taiwan_stock_info()
        df.to_pickle(filePath)
        return df

    def getLatestTradingDate(self):
        """取得最新的交易日期"""
        if self.latestTradingDay is None:
            today = datetime.datetime.today().strftime("%Y-%m-%d")
            dateDf = self.api.taiwan_stock_trading_date(end_date=today)
            self.latestTradingDay = dateDf.tail(1)["date"].iloc[0]
            # 如果在下午三點前就回傳前一天的日期，確保不會在交易日當天就從 API 取得資料，避免資料不完整
            currentTime = datetime.datetime.now().time()
            if currentTime < datetime.time(15, 0):
                self.latestTradingDay = dateDf.tail(2)["date"].iloc[0]

        return self.latestTradingDay


def loadPluginComponent(modulePath, componentName):
    """
    動態載入指定模組中的組件
    支援模組重新載入以獲得最新代碼
    """
    try:
        if modulePath in sys.modules:
            module = importlib.reload(sys.modules[modulePath])
        else:
            module = importlib.import_module(modulePath)
        # 取得指定組件
        component = getattr(module, componentName)
        return component
    except ImportError as e:
        print(f"無法載入模組: {modulePath}, 錯誤: {e}")
    except AttributeError as e:
        print(f"模組 {modulePath} 中找不到組件: {componentName}")
    return None


class Backtest(FinMindApi):
    """基於 Backtrader 的回測系統，繼承 FinMindApi 以獲得資料接口"""

    def __init__(self):
        super().__init__()
        self.result = None

    def runSimulation(self, data, traderFund, feeRate):
        """
        執行回測模擬
        參數: 
            data - 股票資料
            traderFund - 初始資金
            feeRate - 手續費率
        """
        self.traderFund = traderFund
        cerebro = bt.Cerebro()
        data = FinMindDataToBacktrader(data)
        cerebro.adddata(data)

        # 動態載入策略模板
        myTemplate = loadPluginComponent("strategy.run", "template")
        cerebro.addstrategy(myTemplate)
        # 添加分析器：計算回撤、交易統計、自訂交易記錄
        cerebro.addanalyzer(bt.analyzers.DrawDown, _name="drawdown")
        cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name='tradeStats')
        cerebro.addanalyzer(TradeRecorder, _name='myRecorder')
        cerebro.broker.setcash(traderFund)
        cerebro.broker.setcommission(commission=feeRate)
        self.result = cerebro.run()
        self.finalProfit = cerebro.broker.getvalue()
        self.cerebro = cerebro

    def processResult(self):
        """處理回測結果，提取最大回撤、交易統計和交易記錄"""
        firstStrategyResult = self.result[0]
        drawdownData = firstStrategyResult.analyzers.drawdown.get_analysis()
        tradeAnalysis = firstStrategyResult.analyzers.tradeStats.get_analysis()
        finalTrades = firstStrategyResult.analyzers.myRecorder.get_analysis()
        result = {
            "maxDrawdown": drawdownData.max.drawdown,
            "moneyDrawdown": drawdownData.max.moneydown,
            "totalTrades": tradeAnalysis.get('total', {}).get('closed', 0),
            "finalProfit": self.finalProfit,
            "tradingHistory": finalTrades
        }
        return result
