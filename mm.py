import requests
import pandas as pd
import numpy as np
import time

# 俗话说选择比努力更重要。在金融领域，做市商的角色是为特定的证券提供买卖市场，这包括加密货币市场，以保持市场的流动性。“做市”是一个复杂的过程，这需要对市场有深入的理解和精确的决策。在这篇文章中，我们将介绍如何选取正确的市场进行做市，并引入一些特定的指标帮助我们做出决策。

# 一、计算效率值（eff60）

# 首先，了解一个名为"eff60"的指标将对市场的选择有很大帮助。例子中我们以以太坊（ETH）为例，计算其eff60。以下是计算步骤：

# 统计过去n天内（比如n=2天）所有15分钟级别的K线的最高和最低价格之差（hl）之和。定义这个值为sumhl。
# 计算这n天内所有K线的最高价（H）和最低价（L）之差，我们称之为nhl。
# 接着我们定义eff = (sumhl - nhl) / nhl。
# 在最近的1000根15分钟级别的K线中，计算出eff的值，然后计算eff的中位数，命名为eff50。

# 如果当前价格在近60天的低位（即小于(60天最高价 - 60天最低价) * 0.6 + 60天最低价），我们认为这是一个有效的筛选条件。

# 二、计算波动范围（trc50）

# 另一个有用的指标是trc50，这是一个反映价格波动范围的指标。其步骤如下：

# 这次我们定义n天nhl比率= nhl / (n天内所有K线最高价（H） + n天内最低价（L）)。
# 在300天时间段中，我们统计nhl比率的中位数，命名为nhl raito50。

# 三、最终决策

# 有了以上的两个指标后，我们可以进行最重要的市场选择工作了。

# 首先，在当前140个合约品种的ef指标进行从大到小的排序，取eff值最大的前50且 当前时刻该品种eff>eff50，得到集合A。
# 接着，在A集合中取出满足当前nhl ratio>nhl ratio50的品种，得到集合B。

# 我们将把相关数据打印出来，让我们清晰的看到最优的做市合约品种。

# 这些都是关于选择正确的做市市场一些可能的考虑因素。选择正确的市场进行做市需要结合你的个人经验和偏好，以及市场状况的动态变化来做出决定。不论你选择哪个市场进行做市，最关键的是要始终保持对市场的敏锐洞察，时刻关注市场的变动。此外，为了有效管理风险，你还需要定期回顾和调整你的做市策略。只有这样，你才能在这个充满挑战和机遇的市场中获得成功。

# 获取币种列表并过滤出成交量排名前100的交易对
def get_symbols():
    response = requests.get(url="https://fapi.binance.com/fapi/v1/ticker/24hr")
    data = response.json()
    usdt_pairs = [item for item in data if 'USDT' in item['symbol']]

    # 排除部分币种
    excluded_symbols = []
    usdt_pairs = [item for item in usdt_pairs if item['symbol'] not in excluded_symbols]

    # 按成交量排序并取前100个
    sorted_pairs = sorted(usdt_pairs, key=lambda x: float(x['quoteVolume']), reverse=True)
    top_100_symbols = [item['symbol'] for item in sorted_pairs[:100]]

    # 保存24小时成交量信息
    volume_24h = {item['symbol']: float(item['quoteVolume']) for item in sorted_pairs[:100]}

    return top_100_symbols, volume_24h


# 获取历史K线数据
def get_historical_klines(symbol, interval='15m', limit=1000):
    url = f"https://fapi.binance.com/fapi/v1/klines?symbol={symbol}&interval={interval}&limit={limit}"
    while True:
        try:
            response = requests.get(url)
            response.raise_for_status()
            data = response.json()
            df = pd.DataFrame(data)
            df = df.iloc[:, :6]
            df.columns = ['timestamp', 'open', 'high', 'low', 'close', 'volume']
            df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
            df = df.sort_values('timestamp')
            df.set_index('timestamp', inplace=True)
            df = df.astype(float)
            return df
        except (requests.exceptions.RequestException, ValueError, IndexError, KeyError) as e:
            print(f"Error fetching data for {symbol}: {e}. Retrying in 5 seconds...")
            time.sleep(5)


# 计算eff60的函数
def calculate_eff60(df):
    df['hl'] = df['high'] - df['low']
    sumhl = df['hl'].rolling(window=192).sum().dropna()  # 192个15分钟K线大约等于2天
    nhl = df['high'].rolling(window=192).max() - df['low'].rolling(window=192).min()
    eff = (sumhl - nhl) / nhl
    eff50 = eff.median()
    return eff, eff50


# 计算trc50的函数
def calculate_trc50(df):
    nhl_ratio = (df['high'].rolling(window=192).max() - df['low'].rolling(window=192).min()) / \
                (df['high'].rolling(window=192).max() + df['low'].rolling(window=192).min())
    nhl_ratio50 = nhl_ratio.median()
    return nhl_ratio, nhl_ratio50


if __name__ == "__main__":
    symbols, volume_24h = get_symbols()
    eff_results = {}
    trc_results = {}

    for symbol in symbols:
        print(f"Fetching data for {symbol}...")
        df = get_historical_klines(symbol)

        eff, eff50 = calculate_eff60(df)
        nhl_ratio, nhl_ratio50 = calculate_trc50(df)

        eff_results[symbol] = {'eff': eff, 'eff50': eff50}
        trc_results[symbol] = {'nhl_ratio': nhl_ratio, 'nhl_ratio50': nhl_ratio50}

        # 等待一段时间以避免触发API请求限制
        time.sleep(1)

    # 根据eff和trc结果进行筛选
    market_A = {symbol: result for symbol, result in eff_results.items() if result['eff'].iloc[-1] > result['eff50']}
    market_B = {symbol: market_A[symbol] for symbol in market_A if
                trc_results[symbol]['nhl_ratio'].iloc[-1] > trc_results[symbol]['nhl_ratio50']}

    # 为市场集合A和B添加24小时成交量信息
    market_A_with_volume = [(symbol, volume_24h[symbol]) for symbol in market_A]
    market_B_with_volume = [(symbol, volume_24h[symbol]) for symbol in market_B]

    # 按24小时成交量排序
    market_A_sorted = sorted(market_A_with_volume, key=lambda x: x[1], reverse=True)
    market_B_sorted = sorted(market_B_with_volume, key=lambda x: x[1], reverse=True)

    # 打印结果
    print("市场集合A（按24小时成交量排序）：")
    for symbol, volume in market_A_sorted:
        print(f"{symbol}: {volume:.2f}")

    print("\n市场集合B（按24小时成交量排序）：")
    for symbol, volume in market_B_sorted:
        print(f"{symbol}: {volume:.2f}")