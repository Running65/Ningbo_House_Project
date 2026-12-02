# -*- coding: utf-8 -*-
"""把 floor_fix_result.csv 的补采结果合并回 clean_data.csv。

修复对象：clean_data.csv 中「楼层」为空、且「小区名/行政区」错位的 23 条记录。
下架的 1 条用标题推断值兜底。
执行前自动备份 clean_data.csv -> clean_data.csv.bak。
"""
import csv
import os
import shutil

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLEAN = os.path.join(PROJECT, "data", "processed", "clean_data.csv")
FIX = os.path.join(PROJECT, "data", "raw", "floor_fix_result.csv")

# 下架记录的推断值（key=房源链接）→ (行政区, 小区名, 楼层)
FALLBACK = {
    "https://nb.ke.com/ershoufang/103154751474.html": ("海曙区", "汪弄社区", "中楼层"),
}


def main():
    fix_map = {}
    with open(FIX, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            link = r["房源链接"]
            if r["状态"] == "ok":
                fix_map[link] = (r["新行政区"], r["新小区名"], r["新楼层"])
            elif link in FALLBACK:
                fix_map[link] = FALLBACK[link]
            else:
                print(f"警告：下架记录无兜底值，跳过 {link}")

    with open(CLEAN, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        rows = list(reader)

    updated = 0
    for r in rows:
        if not (r.get("楼层") or "").strip() and r["房源链接"] in fix_map:
            district, community, floor = fix_map[r["房源链接"]]
            r["行政区"] = district
            r["小区名"] = community
            r["楼层"] = floor
            updated += 1

    bak = CLEAN + ".bak"
    shutil.copy(CLEAN, bak)
    with open(CLEAN, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    print(f"已更新 {updated} 条，备份在 {bak}")


if __name__ == "__main__":
    main()
