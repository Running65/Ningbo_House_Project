# -*- coding: utf-8 -*-
"""
实时挂牌监控服务（成员 A · 第6周加分项 · 模块5「稳定重连 +4」）

功能：
    1. 模拟数据源：从 data/processed/clean_data.csv 回放房源，模拟「实时挂牌流」
    2. 流式计算：TPS（每秒挂牌频次）/ 滑动窗口平均单价 / 异常检测告警
       —— 此处为「最小可运行版本」，后续由成员 B 的 realtime/analytics.py 接管增强
    3. WebSocket 推送：把聚合结果推给前端
    4. 断线重连：后台数据源任务独立于 WebSocket 连接，
       客户端断开后服务继续运行，客户端可随时重连继续接收

启动：
    python realtime/server.py
    服务地址：ws://localhost:8000/ws    （首页 http://localhost:8000/ 可看服务状态）

推送消息格式（JSON，供成员 C 前端对接）：
    {
        "type": "metrics",
        "ts": 1733123456.789,      # 时间戳（秒）
        "tps": 4.0,                # 每秒挂牌频次
        "avg_price": 12857,        # 滑动窗口平均单价（元/平）
        "window_count": 120,       # 滑动窗口内累计事件数
        "alerts": [                # 最近异常告警（单价超区域均价 2 倍）
            {"time": "12:00:01", "district": "鄞州区", "community": "xx",
             "price": 50000, "district_avg": 19000, "reason": "单价超区域均价2倍"}
        ],
        "recent": [                # 最近若干条挂牌事件（供前端展示）
            {"小区": "xx", "行政区": "鄞州区", "户型": "3室2厅",
             "面积": "120.0", "总价(万)": "200.0", "单价": 16667, "ts": ...}
        ]
    }
"""
import asyncio
import csv
import os
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

# ==================== 配置区 ====================
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLEAN_DATA = os.path.join(PROJECT_ROOT, "data", "processed", "clean_data.csv")

EVENTS_PER_SECOND = 4        # 模拟挂牌速率（条/秒）
WINDOW_SECONDS = 30          # 滑动窗口时长（秒）
QUEUE_MAXLEN = 300           # 定长缓冲队列长度（deque）
ALERT_RATIO = 2.0            # 异常阈值：单价 > 区域均价 × ALERT_RATIO 触发告警
PUSH_INTERVAL = 1.0          # 聚合结果推送间隔（秒）


# ==================== 数据源 ====================
def load_houses():
    """从 clean_data.csv 读取房源，并预计算各区均价（用于异常检测）。"""
    houses = []
    district_prices = {}
    with open(CLEAN_DATA, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try:
                r["单价数值"] = float(r["单价(元/平)"])
            except (ValueError, TypeError):
                continue
            houses.append(r)
            district_prices.setdefault(r["行政区"], []).append(r["单价数值"])
    district_avg = {d: sum(v) / len(v) for d, v in district_prices.items()}
    return houses, district_avg


class SimulatedStream:
    """模拟数据源：从房源列表循环回放，模拟「实时挂牌事件」。"""

    def __init__(self, houses):
        self.houses = houses
        self.idx = 0

    def next_event(self):
        """取下一条房源作为一条挂牌事件（回放到末尾后循环）。"""
        r = self.houses[self.idx % len(self.houses)]
        self.idx += 1
        return {
            "小区": r["小区名"],
            "行政区": r["行政区"],
            "户型": r["户型"],
            "面积": r["面积(平米)"],
            "总价(万)": r["总价(万)"],
            "单价": r["单价数值"],
            "ts": time.time(),
        }


# ==================== 流式计算（最小实现，B 后续接管） ====================
class StreamAnalytics:
    """流式计算：deque 定长缓冲队列 + TPS + 滑动窗口均价 + 异常告警。

    说明：此为实现「模块5 流式计算」的最小可运行版本，成员 B 会将其抽到
    realtime/analytics.py 并增强（更多指标、更细阈值），届时 server 改为 import。
    """

    def __init__(self, district_avg, window=WINDOW_SECONDS, maxlen=QUEUE_MAXLEN):
        self.district_avg = district_avg
        self.window = window
        self.events = deque(maxlen=maxlen)   # 定长缓冲队列
        self.alerts = deque(maxlen=20)       # 最近告警

    def add(self, event):
        """处理一条挂牌事件，更新流式指标。"""
        self.events.append(event)
        avg = self.district_avg.get(event["行政区"])
        if avg and event["单价"] > avg * ALERT_RATIO:
            self.alerts.append({
                "time": datetime.now().strftime("%H:%M:%S"),
                "district": event["行政区"],
                "community": event["小区"],
                "price": event["单价"],
                "district_avg": round(avg),
                "reason": f"单价超区域均价{ALERT_RATIO:.0f}倍",
            })

    def snapshot(self):
        """当前聚合指标快照（TPS 取最近 1 秒，均价取滑动窗口）。"""
        now = time.time()
        # TPS：最近 1 秒内事件数
        tps = sum(1 for e in self.events if now - e["ts"] <= 1.0)
        # 滑动窗口内的事件
        window_events = [e for e in self.events if now - e["ts"] <= self.window]
        prices = [e["单价"] for e in window_events]
        avg_price = round(sum(prices) / len(prices)) if prices else 0
        return {
            "type": "metrics",
            "ts": now,
            "tps": tps,
            "avg_price": avg_price,
            "window_count": len(window_events),
            "alerts": list(self.alerts)[-5:],
            "recent": list(self.events)[-10:],
        }


# ==================== FastAPI 应用 ====================
connected = set()      # 当前已连接的 WebSocket 客户端
stream = None
analytics = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """启动时加载数据源并拉起后台流任务；关闭时清理。"""
    global stream, analytics
    houses, district_avg = load_houses()
    stream = SimulatedStream(houses)
    analytics = StreamAnalytics(district_avg)
    task = asyncio.create_task(stream_loop())
    print(f"[启动] 加载 {len(houses)} 条房源，模拟速率 {EVENTS_PER_SECOND} 条/秒，"
          f"窗口 {WINDOW_SECONDS}s，推送间隔 {PUSH_INTERVAL}s")
    yield
    task.cancel()
    print("[关闭] 服务已停止")


async def stream_loop():
    """后台任务：按速率产生挂牌事件，每秒聚合一次并广播给所有连接。

    该任务独立于 WebSocket 连接运行 —— 即使没有客户端连接（或客户端全部断开），
    数据流仍在回放；客户端重连后立刻能继续收到推送，这就是「稳定重连」的服务端保障。
    """
    while True:
        # 这一秒内产生 EVENTS_PER_SECOND 条挂牌事件
        for _ in range(EVENTS_PER_SECOND):
            analytics.add(stream.next_event())
        # 聚合一次并广播
        metrics = analytics.snapshot()
        for ws in list(connected):
            try:
                await ws.send_json(metrics)
            except Exception:
                connected.discard(ws)   # 发送失败说明连接已断，移除
        await asyncio.sleep(PUSH_INTERVAL)


app = FastAPI(title="宁波二手房实时监控", lifespan=lifespan)


@app.get("/")
async def index():
    return {"status": "ok", "service": "宁波二手房实时监控", "ws_endpoint": "/ws",
            "events_per_second": EVENTS_PER_SECOND, "window_seconds": WINDOW_SECONDS}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    """接受前端连接；客户端断开时移除，重连时重新加入。"""
    await ws.accept()
    connected.add(ws)
    print(f"[连接] 客户端接入（当前 {len(connected)} 个）")
    try:
        while True:
            # 等待客户端消息（心跳/指令）；断开时抛 WebSocketDisconnect
            await ws.receive_text()
    except WebSocketDisconnect:
        connected.discard(ws)
        print(f"[断开] 客户端离开（当前 {len(connected)} 个）")
    except Exception:
        connected.discard(ws)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
