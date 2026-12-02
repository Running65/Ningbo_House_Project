# -*- coding: utf-8 -*-
"""成员C：生成推荐模块前端数据（visualization/recommend_data.js）。

为什么需要这个脚本：
    离线 HTML 以 file:// 打开时浏览器禁止 fetch 本地 JSON（CORS 限制），
    因此沿用 real_data.js 的做法——把数据生成为 JS 常量文件，<script> 引入。

数据来源：
    1. 调用 B 的 recommend.recommend() 引擎（作为 API 使用，不改动其代码），
       生成「不限区域、预算 100 万、Top 30」的推荐结果，供前端表单筛选演示；
    2. 从 clean_data.csv 统计挂牌时长分布（<30 / 30-90 / 90-180 / 180-365 /
       1-2年 / 2年以上），供「挂牌时长分布图」使用。

运行方式（在项目根目录下）：
    python analysis/gen_recommend_js.py
"""
import csv
import json
import os
import re
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "analysis"))

from recommend import recommend  # noqa: E402  B 的推荐引擎，作为 API 调用

CLEAN_DATA_PATH = os.path.join(PROJECT_ROOT, "data", "processed", "clean_data.csv")
OUT_PATH = os.path.join(PROJECT_ROOT, "visualization", "recommend_data.js")

# 与 recommend.py 的 parse_days 同一套解析规则（C 侧仅做可视化统计）
DAYS_RE = re.compile(r"(\d+)\s*(天|周|个?月|年)前")
DURATION_BINS = [
    (0, 30, "30天内"),
    (30, 90, "30-90天"),
    (90, 180, "90-180天"),
    (180, 365, "半年-1年"),
    (365, 730, "1-2年"),
    (730, float("inf"), "2年以上"),
]


def parse_days(text):
    """「8天前发布 / 2月前发布 / 1年前发布」→ 挂牌天数（int），失败返回 -1。"""
    if not text:
        return -1
    m = DAYS_RE.search(text)
    if not m:
        return -1
    num, unit = int(m.group(1)), m.group(2)
    return {"天": num, "周": num * 7, "月": num * 30, "个月": num * 30,
            "年": num * 365}.get(unit, -1)


def duration_distribution():
    """挂牌时长分布：[名称, 数量, 占比]，供柱状图。"""
    with open(CLEAN_DATA_PATH, encoding="utf-8-sig") as f:
        days_list = [parse_days(r.get("发布时间", "")) for r in csv.DictReader(f)]
    total = len(days_list)
    stats = []
    for lo, hi, name in DURATION_BINS:
        cnt = sum(1 for d in days_list if d >= 0 and lo <= d < hi)
        stats.append([name, cnt, round(cnt / total * 100, 1)])
    unknown = sum(1 for d in days_list if d < 0)
    if unknown:
        stats.append(["无法解析", unknown, round(unknown / total * 100, 1)])
    return stats


def main():
    # 引擎示例查询：不限区域、预算 100 万、Top 30，给前端表单留足筛选空间。
    # 注意：市场时机（market/heat）是全量口径，与查询条件无关。
    result = recommend(budget=100, district="不限", top_n=30, save_json=False)
    result["query"] = {"budget": 100, "district": "不限", "top_n": 30}
    result["durationDist"] = duration_distribution()

    js = "// 由 analysis/gen_recommend_js.py 自动生成，勿手改；引擎：analysis/recommend.py（成员B）\n"
    js += "const RECOMMEND = %s;\n" % json.dumps(result, ensure_ascii=False)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(js)

    print(f"已生成 {OUT_PATH}（{len(js)} 字节）")
    print(f"推荐候选：{len(result['recommendations'])} 条；"
          f"挂牌时长分布：{[(d[0], d[1]) for d in result['durationDist']]}")


if __name__ == "__main__":
    main()
