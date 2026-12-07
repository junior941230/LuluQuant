import pyqtgraph as pg
from PyQt6 import QtCore, QtGui
import backtrader as bt
import pandas as pd


class DateAxisItem(pg.AxisItem):
    """自定義日期軸，將數值索引轉換為日期字串顯示"""

    def __init__(self, dates, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.dates = dates  # 傳入格式化後的日期清單，例如 ['2023-01-01', '2023-01-02', ...]

    def tickStrings(self, values, scale, spacing):
        """將 X 軸座標值轉換為對應的日期字串"""
        # values 是 pyqtgraph 傳入目前畫面可見的 X 軸座標值
        result = []
        for v in values:
            idx = int(v)
            if 0 <= idx < len(self.dates):
                result.append(self.dates[idx])
            else:
                result.append("")
        return result


class CandlestickItem(pg.GraphicsObject):
    """K 線圖形物件，使用 QPicture 預先渲染以提升效能"""

    def __init__(self, data):
        pg.GraphicsObject.__init__(self)
        self.datas = data
        self.picture = QtGui.QPicture()
        self.generatePicture()

    def generatePicture(self):
        """將所有 K 線繪製到 QPicture 中，實現高效率批量渲染"""
        # 使用 QPainter 將所有 K 線繪製到 QPicture 中以提升渲染效能
        p = QtGui.QPainter(self.picture)
        candleWidth = 0.5

        upPen = pg.mkPen('r')
        upBrush = pg.mkBrush('r')
        downPen = pg.mkPen('g')
        downBrush = pg.mkBrush('g')
        openSeries = self.datas['open'].to_numpy(copy=False)
        closeSeries = self.datas['close'].to_numpy(copy=False)
        lowSeries = self.datas['min'].to_numpy(copy=False)
        highSeries = self.datas['max'].to_numpy(copy=False)

        for i in range(len(self.datas)):
            # 紅漲綠跌邏輯：開盤價 < 收盤價則紅色（上漲），否則綠色（下跌）
            openPrice = openSeries[i]
            closePrice = closeSeries[i]
            lowPrice = lowSeries[i]
            highPrice = highSeries[i]
            if openPrice * closePrice * lowPrice * highPrice == 0:
                continue  # 跳過價格為零的 K 線，避免繪製異常
            if openPrice < closePrice:
                p.setPen(upPen)
                p.setBrush(upBrush)
            else:
                p.setPen(downPen)
                p.setBrush(downBrush)

            # 1. 繪製上下影線 (高低點)
            p.drawLine(QtCore.QPointF(i + candleWidth / 2, lowPrice),
                       QtCore.QPointF(i + candleWidth / 2, highPrice))

            # 2. 繪製實體部分 (開收盤)
            # QRectF(x, y, width, height) -> 注意 height 若為負值會自動處理
            rect = QtCore.QRectF(i, openPrice, candleWidth,
                                 closePrice - openPrice)
            p.drawRect(rect)

        p.end()

    def paint(self, p, *args):
        """每一幀只需繪製這張預先渲染好的 Picture"""
        p.drawPicture(0, 0, self.picture)

    def boundingRect(self):
        """必須回傳圖形的邊界，PyQtGraph 才能正確處理縮放和互動"""
        return QtCore.QRectF(self.picture.boundingRect())


class StrategyItem(pg.GraphicsObject):
    """交易策略標示物件，顯示進場和出場訊號"""

    def __init__(self, data, tradingHistory):
        pg.GraphicsObject.__init__(self)
        # 避免更動原始 data，使用 copy
        self.dataFrame = data.copy()
        self.dataFrame['date'] = pd.to_datetime(self.dataFrame['date'])
        self.dataFrame.set_index('date', inplace=True)
        lookupDataFrame = self.dataFrame[['max', 'min']].copy()
        lookupDataFrame.index = lookupDataFrame.index.strftime('%Y-%m-%d')
        self.priceLookup = lookupDataFrame.to_dict(orient='index')

        self.tradingHistory = tradingHistory
        self.picture = QtGui.QPicture()
        self.generatePicture()

    def generatePicture(self):
        """繪製所有進場和出場訊號標示"""
        p = QtGui.QPainter(self.picture)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        inPen = pg.mkPen("#f59542")
        inBrush = pg.mkBrush("#f59542")
        outPen = pg.mkPen("#42f5e3")
        outBrush = pg.mkBrush("#42f5e3")

        for trade in self.tradingHistory:
            # 取得日期字串
            dayIn = bt.num2date(trade.dtopen).strftime('%Y-%m-%d')
            dayOut = bt.num2date(trade.dtclose).strftime('%Y-%m-%d')
            # 參數設定
            price = trade.price
            signalWidth = 1.5  # 稍微放寬寬度，視覺較清楚
            signalHeight = price / 200  # 根據股價位階調整
            padding = price / 200      # 與 K 線的間距
            # 進場訊號繪製
            targetIn = self.priceLookup.get(dayIn)
            if targetIn is not None:
                # 進場標示：倒三角形（指向最高價上方）
                p.setPen(inPen)
                p.setBrush(inBrush)
                topY = targetIn["max"] + padding + signalHeight
                baropen = trade.baropen
                p1 = QtCore.QPointF(baropen - signalWidth, topY)
                p2 = QtCore.QPointF(baropen, topY)
                p3 = QtCore.QPointF(baropen - signalWidth / 2,
                                    targetIn["max"] + padding)
                p.drawPolygon((p1, p2, p3))

            # 出場訊號繪製
            targetOut = self.priceLookup.get(dayOut)
            if targetOut is not None:
                # 出場標示：正三角形（指向最低價下方）
                p.setPen(outPen)
                p.setBrush(outBrush)
                bottomY = targetOut["min"] - padding - signalHeight
                barclose = trade.barclose
                p1 = QtCore.QPointF(barclose - signalWidth, bottomY)
                p2 = QtCore.QPointF(barclose, bottomY)
                p3 = QtCore.QPointF(barclose - signalWidth / 2,
                                    targetOut["min"] - padding)
                p.drawPolygon((p1, p2, p3))

        p.end()

    def paint(self, p, *args):
        """繪製預先渲染好的交易訊號"""
        p.drawPicture(0, 0, self.picture)

    def boundingRect(self):
        """回傳邊界矩形，防止圖形為空時發生錯誤"""
        # 如果 picture 為空，提供一個預設的最小矩形防止報錯
        rect = QtCore.QRectF(self.picture.boundingRect())
        if rect.isEmpty():
            return QtCore.QRectF(0, 0, 1, 1)
        return rect


def showResult(UI, stockData, traderFund, result):
    # 更改顏色
    if result['finalProfit'] > 0:
        UI.ind1.setStyleSheet("color: green")  # 最終盈虧 - 綠色
    elif result['finalProfit'] < 0:
        UI.ind1.setStyleSheet("color: red")  # 最終盈虧 - 紅色
    print(f"最大回撤: {result['moneyDrawdown']}")
    UI.ind1.setText(
        f"最終盈虧: {result['finalProfit']:.2f} ({(result['finalProfit'] / traderFund - 1) * 100:.2f}%)")

    UI.ind2.setStyleSheet("color: red")  # 最大回撤 - 紅色
    UI.ind2.setText(f"最大回撤: {result['maxDrawdown'] / 100.0:.2%}")
    UI.ind3.setText(f"交易次數: {result['totalTrades']}")
    UI.ind4.setText(
        f"勝率: {result['totalTrades'] and (result['finalProfit'] > 0) / result['totalTrades']:.2%}")
    UI.ind5.setText(
        f"獲利因子: {result['finalProfit'] / abs(result['finalProfit']) if result['finalProfit'] != 0 else 'N/A'}")
