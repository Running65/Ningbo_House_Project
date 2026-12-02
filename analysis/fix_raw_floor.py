# -*- coding: utf-8 -*-
"""把补采结果合并回 raw_data.csv，修复 30 条楼层错位记录。

- 23 条：用 floor_fix_result.csv 的详情页补采结果（准确）
- 7 条：被 clean 去重删除的重复房源，从标题推断（均为鄞州区）
执行前自动备份 raw_data.csv -> raw_data.csv.bak
"""
import csv
import os
import re
import shutil

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(PROJECT, "data", "raw", "raw_data.csv")
FIX = os.path.join(PROJECT, "data", "raw", "floor_fix_result.csv")

# 7 条被 clean 去重删除的重复房源（链接 → 行政区、小区名），楼层从错位值提取
EXTRA = {
    "https://nb.ke.com/ershoufang/103152721254.html": ("鄞州区", "景瑞红翎台"),
    "https://nb.ke.com/ershoufang/103151519457.html": ("鄞州区", "林语芳庭"),
    "https://nb.ke.com/ershoufang/103153690894.html": ("鄞州区", "景瑞望府"),
    "https://nb.ke.com/ershoufang/103138422476.html": ("鄞州区", "林语芳庭"),
    "https://nb.ke.com/ershoufang/103146431051.html": ("鄞州区", "林语芳庭"),
    "https://nb.ke.com/ershoufang/103141155442.html": ("鄞州区", "林语芳庭"),
    "https://nb.ke.com/ershoufang/103137210890.html": ("鄞州区", "林语芳庭"),
}


def extract_floor(text):
    """从错位的「小区名」字段（如「中楼层(共6层)」）提取楼层。"""
    m = re.search(r"[高中低]楼层", text or "")
    return m.group(0) if m else ""


def main():
    fix_map = {}
    with open(FIX, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            link = r["房源链接"]
            if r["状态"] == "ok":
                fix_map[link] = (r["新行政区"], r["新小区名"], r["新楼层"])
    # 下架的 1 条（汪弄，clean 里已用推断值）也补进 raw 修复映射
    fix_map["https://nb.ke.com/ershoufang/103154751474.html"] = ("海曙区", "汪弄社区", "中楼层")

    with open(RAW, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        rows = list(reader)

    updated = 0
    for r in rows:
        if (r.get("楼层") or "").strip():
            continue
        link = r["房源链接"]
        if link in fix_map:
            district, community, floor = fix_map[link]
        elif link in EXTRA:
            district, community = EXTRA[link]
            floor = extract_floor(r["小区名"])
        else:
            continue
        r["行政区"] = district
        r["小区名"] = community
        r["楼层"] = floor
        updated += 1

    bak = RAW + ".bak"
    shutil.copy(RAW, bak)
    with open(RAW, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    print(f"raw 已更新 {updated} 条，备份在 {bak}")


if __name__ == "__main__":
    main()
