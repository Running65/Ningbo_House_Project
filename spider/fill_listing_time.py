# -*- coding: utf-8 -*-
"""
补采房源「挂牌时间」（CDP 版 · 成员A · 第6周数据完善）

背景：老师指出列表页「发布时间」是模糊相对时间（「1年前」等），
     本脚本访问房源详情页，提取具体「挂牌时间」（如 2026年09月14日）。
     结果新增「挂牌日期」列，保留原始「发布时间」字段不动。

用法：
    python spider/fill_listing_time.py        # 补采全部（支持断点续传）
    python spider/fill_listing_time.py 3      # 只补采前 3 条（测试）

输出：data/raw/listing_time_result.csv（房源链接, 挂牌日期, 状态）
     （不直接改 clean_data，先核对再合并）
"""
import csv
import os
import random
import re
import sys
import time
from datetime import datetime

os.environ["PLAYWRIGHT_BROWSERS_PATH"] = r"D:\ms-playwright"

from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup

CLEAN_DATA = "data/processed/clean_data.csv"
RESULT = "data/raw/listing_time_result.csv"
DELAY_RANGE = (8, 8)          # 固定 8 秒：1 小时内跑完 335 条，兼顾安全
FIELDS = ["房源链接", "挂牌日期", "状态"]


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def extract_listing_time(html):
    """从详情页提取「挂牌时间」，返回 'YYYY年MM月DD日'，失败返回空串。"""
    soup = BeautifulSoup(html, "html.parser")
    for span in soup.select("span.label"):
        if span.get_text(strip=True) == "挂牌时间":
            li = span.find_parent("li")
            if li:
                text = li.get_text(" ", strip=True)
                m = re.search(r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日", text)
                if m:
                    return f"{m.group(1)}年{int(m.group(2)):02d}月{int(m.group(3)):02d}日"
    return ""


def is_blocked(page):
    """检测是否被验证码/登录拦截。"""
    t = page.title() or ""
    return "CAPTCHA" in t or "captcha" in page.url or "login" in page.url or "验证" in t


def wait_unblock(page):
    """遇到验证码，暂停等用户手动完成验证，最多等 300 秒。"""
    log("[验证码] 检测到人机验证/登录，请在浏览器窗口手动完成验证，脚本等待中...")
    start = time.time()
    while time.time() - start < 300:
        time.sleep(5)
        if not is_blocked(page):
            log("[验证码] 已通过，继续")
            return True
    return False


def load_todo(project_root):
    """读 clean_data.csv，返回 [(链接, 行政区, 小区名)] 列表。"""
    path = os.path.join(project_root, CLEAN_DATA)
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return [(r["房源链接"], r["行政区"], r["小区名"]) for r in rows]


def load_done(project_root):
    """读已有结果，返回已处理链接集合（用于断点续传）。"""
    path = os.path.join(project_root, RESULT)
    done = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                done.add(r["房源链接"])
    return done


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    todo = load_todo(project_root)
    done = load_done(project_root)
    remaining = [x for x in todo if x[0] not in done]
    log(f"共 {len(todo)} 条，已完成 {len(done)} 条，待补采 {len(remaining)} 条"
        + (f"（本次只跑前 {limit} 条）" if limit else ""))

    result_path = os.path.join(project_root, RESULT)
    os.makedirs(os.path.dirname(result_path), exist_ok=True)
    is_new = not os.path.exists(result_path) or os.path.getsize(result_path) == 0
    out = open(result_path, "a", newline="", encoding="utf-8-sig")
    writer = csv.DictWriter(out, fieldnames=FIELDS)
    if is_new:
        writer.writeheader()

    with sync_playwright() as p:
        port = int(sys.argv[2]) if len(sys.argv) > 2 else 9222
        browser = p.chromium.connect_over_cdp(f"http://localhost:{port}")
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        for i, (link, district, community) in enumerate(remaining, 1):
            if limit and i > limit:
                break
            row = {"房源链接": link, "挂牌日期": "", "状态": "ok"}
            try:
                page.goto(link, timeout=60000, wait_until="domcontentloaded")
                page.wait_for_timeout(1500)
                # 遇到验证码：暂停等用户手动过，而不是继续硬采产生无效记录
                if is_blocked(page):
                    if not wait_unblock(page):
                        log("验证码超时未通过，停止本次采集")
                        break
                    page.wait_for_timeout(1500)
                date = extract_listing_time(page.content())
                row["挂牌日期"] = date
                if not date:
                    row["状态"] = "无挂牌时间/可能下架"
                log(f"[{i}/{len(remaining)}] {district} {community} → {date or '无'}")
            except Exception as e:
                row["状态"] = f"error: {e}"
                log(f"[{i}/{len(remaining)}] 失败 {link}: {e}")
            writer.writerow(row)
            out.flush()
            time.sleep(random.uniform(*DELAY_RANGE))

    out.close()
    log(f"完成，结果已追加到 {result_path}")


if __name__ == "__main__":
    main()
