#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sync_manifest.py — 系统清单生成与对比（双环境同步的判断依据）

背景
----
云主机（vm）是主库，本地 Windows 是只读副本。云主机是内网地址
（169.254.x），本地 Windows **直连不到**，所以无法做到"本地开机直连拉取"。
本脚本提供的是判断依据：
  1. 各端生成自己的清单（文件路径 + 大小 + sha256）
  2. 对比两份清单，输出差异清单
  3. 助手据此把差异文件打包上传（FileBatchUpload）再回本地覆盖

用法
----
    python3 sync_manifest.py --write [输出名]        # 生成本端清单
    python3 sync_manifest.py --compare A.json B.json # 对比两份清单
    python3 sync_manifest.py --diff-summary A.json B.json  # 只看结论行

关键约定
--------
- 对比**只看 size + sha256，不看 mtime**。跨环境传输后 mtime 必然变成下载时间，
  用 mtime 比会全报差异。
- 分级：P1（影响正确性，必须一致）/ P2（归档，允许滞后）。
"""
import argparse
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# 扫描范围
# ---------------------------------------------------------------------------
# 顶层纳入清单的扩展名
TOP_EXT = (".py", ".json", ".md")

# 顶层排除的精确文件名（清单自身、临时产物）
TOP_EXCLUDE_EXACT = {
    "sync_manifest_cloud.json",
    "sync_manifest_local.json",
    "sync_diff.json",
}

# 顶层排除的子串（临时打包、缓存）
TOP_EXCLUDE_SUBSTR = ("__pycache__", ".zip", ".tmp", ".bak")

# 子目录扫描：目录 -> (递归?, 扩展名过滤)
SUBDIRS = {
    "reports": (False, (".md",)),
    "logs": (False, (".log",)),
    "dataset": (False, None),
}

# rounds/ 是每轮归档（含原始 HTML），文件多且不影响正确性 -> P2
ROUNDS_DIR = "rounds"

# SKILL.md 不在库内（在 .user_skills 下），但承载全部硬性规则，必须纳入清单。
# 两侧路径不同，这里只登记文件本身，比对时按相对名 "SKILL.md" 对齐。
SKILL_PATH_CLOUD = "/home/user/.doubao/agent_mode/workspace/.user_skills/football-prediction/SKILL.md"
SKILL_PATH_LOCAL = (r"C:\Users\Administrator\AppData\Local\Doubao\User Data\Default"
                    r"\.doubao\agent_mode\workspace\.user_skills\football-prediction\SKILL.md")

# P2 前缀：允许滞后的归档类
P2_PREFIXES = ("rounds/",)

# 单文件 hash 上限：超过则只记 size（避免超大文件拖慢开机自检）
HASH_LIMIT = 200 * 1024 * 1024  # 200 MB


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _skip_top(name):
    if name in TOP_EXCLUDE_EXACT:
        return True
    return any(s in name for s in TOP_EXCLUDE_SUBSTR)


def _entry(root, rel, do_hash=True):
    full = os.path.join(root, rel)
    try:
        size = os.path.getsize(full)
    except OSError:
        return None
    digest = None
    if do_hash and size <= HASH_LIMIT:
        try:
            digest = _sha256(full)
        except OSError:
            digest = None
    return {
        "size": size,
        "sha256": digest,
        "mtime": int(os.path.getmtime(full)),
    }


def build(root=HERE, label="unknown"):
    files = {}

    # 顶层
    try:
        names = sorted(os.listdir(root))
    except OSError:
        names = []
    for n in names:
        if _skip_top(n):
            continue
        if not n.lower().endswith(TOP_EXT):
            continue
        if not os.path.isfile(os.path.join(root, n)):
            continue
        e = _entry(root, n)
        if e:
            files[n] = e

    # 固定子目录
    for d, (recursive, exts) in SUBDIRS.items():
        dpath = os.path.join(root, d)
        if not os.path.isdir(dpath):
            continue
        for dirpath, _dirnames, filenames in os.walk(dpath):
            for fn in sorted(filenames):
                if exts and not fn.lower().endswith(exts):
                    continue
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                e = _entry(root, rel)
                if e:
                    files[rel] = e
            if not recursive:
                break

    # rounds 归档：只记文件数 + 总大小（134+ 个原始 HTML，逐个 hash 无意义）
    rpath = os.path.join(root, ROUNDS_DIR)
    rounds = {}
    if os.path.isdir(rpath):
        for day in sorted(os.listdir(rpath)):
            dp = os.path.join(rpath, day)
            if not os.path.isdir(dp):
                continue
            cnt = 0
            total = 0
            for dirpath, _d, filenames in os.walk(dp):
                for fn in filenames:
                    try:
                        total += os.path.getsize(os.path.join(dirpath, fn))
                        cnt += 1
                    except OSError:
                        pass
            rounds[day] = {"count": cnt, "bytes": total}

    return {
        "label": label,
        "root": root,
        "generated_at": int(__import__("time").time()),
        "file_count": len(files),
        "files": files,
        "rounds": rounds,
    }


def attach_skill(man):
    """把 SKILL.md 纳入清单（统一登记为 "SKILL.md"，路径两端不同但内容要一致）。"""
    cand = SKILL_PATH_LOCAL if os.name == "nt" else SKILL_PATH_CLOUD
    e = _entry(os.path.dirname(cand), os.path.basename(cand))
    if e:
        man["files"]["SKILL.md"] = e
        man["file_count"] = len(man["files"])
        man["skill_path"] = cand
    else:
        man["skill_path"] = None
        man["skill_missing"] = True
    return man


# ---------------------------------------------------------------------------
# 对比
# ---------------------------------------------------------------------------
def _tier(rel):
    return "P2" if rel.startswith(P2_PREFIXES) else "P1"


def _same(a, b):
    if a is None or b is None:
        return False
    # 大小不同直接判异（省一次 hash 比较）
    if a.get("size") != b.get("size"):
        return False
    # 任一方无 hash（如超限）则仅凭 size 判同
    if a.get("sha256") is None or b.get("sha256") is None:
        return True
    return a["sha256"] == b["sha256"]


def compare(man_a, man_b):
    """A 为主库（云主机），B 为副本（本地）。"""
    fa = man_a.get("files", {})
    fb = man_b.get("files", {})

    only_a = sorted(set(fa) - set(fb))
    only_b = sorted(set(fb) - set(fa))
    common = sorted(set(fa) & set(fb))
    differ = [k for k in common if not _same(fa[k], fb[k])]

    p1 = [k for k in (only_a + only_b + differ) if _tier(k) == "P1"]
    p2 = [k for k in (only_a + only_b + differ) if _tier(k) == "P2"]

    # rounds 归档差异
    ra = man_a.get("rounds", {})
    rb = man_b.get("rounds", {})
    rounds_diff = []
    for day in sorted(set(ra) | set(rb)):
        va = ra.get(day)
        vb = rb.get(day)
        if va is None:
            rounds_diff.append({"day": day, "note": "仅本地有", "local": vb})
        elif vb is None:
            rounds_diff.append({"day": day, "note": "仅主库有", "cloud": va})
        elif va.get("count") != vb.get("count"):
            rounds_diff.append({"day": day, "note": "文件数不同",
                                "cloud": va, "local": vb})

    return {
        "only_in_a": only_a,
        "only_in_b": only_b,
        "differ": differ,
        "p1": p1,
        "p2": p2,
        "rounds_diff": rounds_diff,
        "in_sync_p1": len(p1) == 0,
    }


def _load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _print_report(man_a, man_b, d, name_a, name_b):
    out = sys.stdout
    out.write("=== 同步对比 ===\n")
    out.write("  主库: %s (%d 文件)\n" % (name_a, man_a.get("file_count", 0)))
    out.write("  副本: %s (%d 文件)\n" % (name_b, man_b.get("file_count", 0)))
    out.write("\n")

    if d["in_sync_p1"]:
        out.write("  P1（脚本/数据/报告/规则）: 一致，无需同步\n")
    else:
        out.write("  P1 差异 %d 项（必须补齐）:\n" % len(d["p1"]))
        if d["only_in_a"]:
            out.write("    仅主库有 %d:\n" % len(d["only_in_a"]))
            for k in d["only_in_a"]:
                out.write("      + %-34s %10d B\n" % (k, man_a["files"][k]["size"]))
        if d["only_in_b"]:
            out.write("    仅本地有 %d（本地新增，疑似越权改动，需核查）:\n" % len(d["only_in_b"]))
            for k in d["only_in_b"]:
                out.write("      - %-34s %10d B\n" % (k, man_b["files"][k]["size"]))
        if d["differ"]:
            out.write("    内容不同 %d:\n" % len(d["differ"]))
            for k in d["differ"]:
                out.write("      ~ %-34s 主库 %d B / 本地 %d B\n" % (
                    k, man_a["files"][k]["size"], man_b["files"][k]["size"]))

    if d["rounds_diff"]:
        out.write("\n  P2 归档差异 %d 天（允许滞后，不影响正确性）:\n" % len(d["rounds_diff"]))
        for r in d["rounds_diff"]:
            out.write("    %s: %s\n" % (r["day"], r["note"]))
    else:
        out.write("  P2 归档: 一致\n")

    out.write("\n  结论: %s\n" % (
        "P1 已一致" if d["in_sync_p1"] else "P1 有差异，需同步 %d 项" % len(d["p1"])))


def main():
    ap = argparse.ArgumentParser(description="系统清单生成与对比")
    ap.add_argument("--write", nargs="?", const="sync_manifest_local.json",
                    metavar="NAME", help="生成本端清单")
    ap.add_argument("--label", default=None, help="清单标签（cloud/local）")
    ap.add_argument("--compare", nargs=2, metavar=("A", "B"),
                    help="对比两份清单，A 为主库")
    ap.add_argument("--diff-summary", nargs=2, metavar=("A", "B"),
                    help="只输出结论行（适合开机自检）")
    ap.add_argument("--out", default=None, help="对比结果写盘路径")
    args = ap.parse_args()

    if args.write:
        label = args.label or ("cloud" if os.name != "nt" else "local")
        man = build(HERE, label)
        man = attach_skill(man)
        path = os.path.join(HERE, args.write)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(man, f, ensure_ascii=False, indent=1)
        sys.stdout.write("清单已写: %s\n" % path)
        sys.stdout.write("  标签 %s, 文件 %d, rounds %d 天\n" % (
            label, man["file_count"], len(man["rounds"])))
        if man.get("skill_missing"):
            sys.stdout.write("  警告: SKILL.md 未找到 (%s)\n" % man.get("skill_path"))
        else:
            sys.stdout.write("  SKILL.md: %d B\n" % man["files"]["SKILL.md"]["size"])
        return 0

    if args.compare or args.diff_summary:
        pair = args.compare or args.diff_summary
        try:
            man_a = _load(pair[0])
            man_b = _load(pair[1])
        except (OSError, json.JSONDecodeError) as e:
            sys.stderr.write("读取清单失败: %s\n" % e)
            return 2
        d = compare(man_a, man_b)
        if args.diff_summary:
            if d["in_sync_p1"]:
                sys.stdout.write("SYNC_OK P1 一致 (主库 %d / 本地 %d 文件)\n" % (
                    man_a.get("file_count", 0), man_b.get("file_count", 0)))
            else:
                sys.stdout.write("SYNC_NEEDED P1 差异 %d 项: %s\n" % (
                    len(d["p1"]), ", ".join(d["p1"][:12])))
            if d["only_in_b"]:
                sys.stdout.write("WARNING 本地存在主库没有的文件: %s\n" % (
                    ", ".join(d["only_in_b"][:8])))
            if d["rounds_diff"]:
                sys.stdout.write("P2 归档滞后 %d 天\n" % len(d["rounds_diff"]))
        else:
            _print_report(man_a, man_b, d, pair[0], pair[1])

        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
        return 0 if d["in_sync_p1"] else 1

    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
