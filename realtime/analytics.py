# -*- coding: utf-8 -*-
"""
流式计算模块（成员 B · 第6周加分项 · 模块「流式计算 +5」）

从 server.py 的最小实现抽出为独立模块，server.py 改为 `from analytics import StreamAnalytics`。

在最小实现（deque 定长缓冲 + TPS + 滑动窗口均价 + 异常告警）基础上的 3 项增强：
    1. 峰值 TPS：滑动窗口内按秒分桶，取最高 1 秒事件数
    2. 窗口中位数单价：比均值更抗极端值，作为均价的补充指标
    3. 告警分级：单价 > 区域均价 2 倍为「提醒」，3 倍以上为「严重」

推送 JSON 字段（向后兼容，新增 peak_tps / median_price / alerts[].level）：
    {
        "type": "metrics", "ts": ..., "tps": ..., "avg_price": ...,
        "median_price": ...,       # 窗口中位数单价（元/平）
        "peak_tps": ...,           # 窗口内最高 1 秒事件数
        "window_count": ..., "alerts": [...], "recent": [...]
    }
"""
import time
from collections import deque
from datetime import datetime

# ==================== 默认参数（与 server.py 配置区保持一致） ====================
WINDOW_SECONDS = 30          # 滑动窗口时长（秒）
QUEUE_MAXLEN = 300           # 定长缓冲队列长度（deque）
ALERT_RATIO = 2.0            # 提醒阈值：单价 > 区域均价 × 2
SEVERE_RATIO = 3.0           # 严重阈值：单价 > 区域均价 × 3
ALERT_KEEP = 20              # 最近告警保留条数


class StreamAnalytics:
    """流式计算：deque 定长缓冲队列 + TPS + 滑动窗口均价/中位数 + 分级异常告警。"""

    def __init__(self, district_avg, window=WINDOW_SECONDS, maxlen=QUEUE_MAXLEN,
                 alert_ratio=ALERT_RATIO):
        self.district_avg = district_avg
        self.window = window
        self.alert_ratio = alert_ratio
        self.events = deque(maxlen=maxlen)   # 定长缓冲队列
        self.alerts = deque(maxlen=ALERT_KEEP)  # 最近告警

    def add(self, event):
        """处理一条挂牌事件，更新流式指标。"""
        self.events.append(event)
        avg = self.district_avg.get(event["行政区"])
        if avg and event["单价"] > avg * self.alert_ratio:
            level = "严重" if event["单价"] > avg * SEVERE_RATIO else "提醒"
            self.alerts.append({
                "time": datetime.now().strftime("%H:%M:%S"),
                "district": event["行政区"],
                "community": event["小区"],
                "price": event["单价"],
                "district_avg": round(avg),
                "level": level,
                "reason": f"单价超区域均价{self.alert_ratio:.0f}倍",
            })

    def snapshot(self):
        """当前聚合指标快照（TPS 取最近 1 秒，均价/中位数取滑动窗口）。"""
        now = time.time()
        recent = [e for e in self.events if now - e["ts"] <= self.window]
        # TPS：最近 1 秒内事件数；峰值 TPS：窗口内按秒分桶取最高
        tps = sum(1 for e in self.events if now - e["ts"] <= 1.0)
        per_second = {}
        for e in recent:
            per_second[int(e["ts"])] = per_second.get(int(e["ts"]), 0) + 1
        peak_tps = max(per_second.values()) if per_second else 0
        # 均价与中位数
        prices = sorted(e["单价"] for e in recent)
        avg_price = round(sum(prices) / len(prices)) if prices else 0
        n = len(prices)
        median_price = (round((prices[n // 2 - 1] + prices[n // 2]) / 2)
                        if n % 2 == 0 and n > 0 else round(prices[n // 2]) if n else 0)
        return {
            "type": "metrics",
            "ts": now,
            "tps": tps,
            "peak_tps": peak_tps,
            "avg_price": avg_price,
            "median_price": median_price,
            "window_count": n,
            "alerts": list(self.alerts)[-5:],
            "recent": list(self.events)[-10:],
        }
