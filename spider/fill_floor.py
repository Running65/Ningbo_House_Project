# -*- coding: utf-8 -*-
"""补采楼层错位记录（CDP 版）：访问详情页，取正确的小区名 / 行政区 / 楼层。

用法：
    python spider/fill_floor.py        # 补采全部楼层为空的记录
    python spider/fill_floor.py 3      # 只补采前 3 条（测试用）

前提：Chrome 已带 --remote-debugging-port=9222 启动并登录贝壳。
输出：data/raw/floor_fix_result.csv（补采结果，不直接覆盖 clean_data，先人工核对）。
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

DISTRICTS = ["鄞州区", "海曙区", "江北区", "镇海区", "北仑区", "奉化区",
             "象山县", "宁海县", "慈溪市", "余姚市", "前湾新区"]

OUT_FIELDS = ["房源链接", "原行政区", "原小区名", "新行政区", "新小区名", "新楼层", "状态"]


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def load_missing(project_root):
    path = os.path.join(project_root, "data", "processed", "clean_data.csv")
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return [r for r in rows if not (r.get("楼层") or "").strip()]


def parse_detail(html):
    soup = BeautifulSoup(html, "html.parser")
    info = {"新小区名": "", "新行政区": "", "新楼层": ""}

    el = soup.select_one(".communityName a")
    if el:
        info["新小区名"] = el.get_text(strip=True)

    area_el = soup.select_one(".areaName")
    if area_el:
        area_text = area_el.get_text(" ", strip=True)
        for d in DISTRICTS:
            if d in area_text:
                info["新行政区"] = d
                break

    base = soup.select_one(".base")
    if base:
        base_text = base.get_text(" ", strip=True)
        m = re.search(r"[高中低]楼层", base_text)
        if m:
            info["新楼层"] = m.group(0)

    # 判断是否下架：标题含「下架」或三个关键字段全空
    title = soup.title.get_text(strip=True) if soup.title else ""
    if "下架" in title or (not info["新小区名"] and not info["新行政区"] and not info["新楼层"]):
        info["_sold"] = True
    return info


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 0  # 0 = 全部
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    missing = load_missing(project_root)
    log(f"待补采 {len(missing)} 条" + (f"（本次只跑前 {limit} 条）" if limit else ""))

    results = []
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://localhost:9222")
        context = browser.contexts[0]
        page = context.pages[0] if context.pages else context.new_page()

        for i, r in enumerate(missing, 1):
            if limit and i > limit:
                break
            url = r["房源链接"]
            row = {
                "房源链接": url,
                "原行政区": r["行政区"],
                "原小区名": r["小区名"],
                "新行政区": "", "新小区名": "", "新楼层": "", "状态": "ok",
            }
            try:
                page.goto(url, timeout=60000, wait_until="domcontentloaded")
                page.wait_for_timeout(1500)
                info = parse_detail(page.content())
                row["新行政区"] = info["新行政区"]
                row["新小区名"] = info["新小区名"]
                row["新楼层"] = info["新楼层"]
                if info.get("_sold"):
                    row["状态"] = "可能下架"
                log(f"[{i}/{len(missing)}] {row['新行政区']} | {row['新小区名']} | "
                    f"{row['新楼层']} | {row['状态']}")
            except Exception as e:
                row["状态"] = f"error: {e}"
                log(f"[{i}/{len(missing)}] 失败 {url}: {e}")
            results.append(row)
            if i < len(missing):
                time.sleep(random.uniform(4, 7))

    out_dir = os.path.join(project_root, "data", "raw")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "floor_fix_result.csv")
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=OUT_FIELDS)
        writer.writeheader()
        writer.writerows(results)
    log(f"完成，结果已保存到 {out_path}（共 {len(results)} 条）")


if __name__ == "__main__":
    main()
