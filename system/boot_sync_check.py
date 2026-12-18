# -*- coding: utf-8 -*-
"""
boot_sync_check.py — 本地开机自检（Windows 专用）

用途
----
电脑关机期间云主机照常工作，开机后本地可能落后。本脚本在开机时自动运行：
  1. 重新生成本地清单（sync_manifest_local.json）
  2. 与云主机清单（sync_manifest_cloud.json）比对
  3. 把结论写进 sync_status.txt，供助手下次对话直接读取

为什么只做检测、不做自动拉取
----------------------------
云主机是内网地址（169.254.x），本地 Windows 直连不到，也没有固定公网入口。
传输只能走「助手打包 → FileBatchUpload → 本地下载覆盖」，这一步必须由助手
在会话里执行。所以开机时先把差异算清楚，助手一开口就能直接补，不用先摸底。

清单缺失时
----------
若 sync_manifest_cloud.json 不在本地，说明本地落后太多或从未同步，
直接标记 NEEDS_FULL_SYNC，交给助手处理。

用法
----
    python boot_sync_check.py            # 正常自检
    python boot_sync_check.py --quiet    # 只写状态文件，不打印
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    import sync_manifest as sm
except ImportError as e:
    with open(os.path.join(HERE, "sync_status.txt"), "w", encoding="utf-8") as f:
        f.write("ERROR 导入 sync_manifest 失败: %s\n" % e)
    sys.exit(2)

CLOUD_MAN = os.path.join(HERE, "sync_manifest_cloud.json")
LOCAL_MAN = os.path.join(HERE, "sync_manifest_local.json")
STATUS = os.path.join(HERE, "sync_status.txt")


def main():
    quiet = "--quiet" in sys.argv

    def say(s):
        if not quiet:
            sys.stdout.write(s + "\n")

    lines = []
    lines.append("自检时间: %s" % time.strftime("%Y-%m-%d %H:%M:%S"))

    # 1) 生成本地清单
    try:
        man_local = sm.build(HERE, "local")
        man_local = sm.attach_skill(man_local)
        with open(LOCAL_MAN, "w", encoding="utf-8") as f:
            json.dump(man_local, f, ensure_ascii=False, indent=1)
        lines.append("本地清单: %d 文件, rounds %d 天" % (
            man_local["file_count"], len(man_local["rounds"])))
    except Exception as e:
        lines.append("结论: ERROR 生成本地清单失败: %s" % e)
        with open(STATUS, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        say("\n".join(lines))
        return 2

    # 2) 云主机清单是否存在
    if not os.path.isfile(CLOUD_MAN):
        lines.append("结论: NEEDS_FULL_SYNC 本地无云主机清单，需助手全量同步")
        with open(STATUS, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        say("\n".join(lines))
        return 1

    try:
        with open(CLOUD_MAN, "r", encoding="utf-8") as f:
            man_cloud = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        lines.append("结论: ERROR 云主机清单损坏: %s" % e)
        with open(STATUS, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        say("\n".join(lines))
        return 2

    lines.append("云主机清单: %d 文件 (生成于 %s)" % (
        man_cloud.get("file_count", 0),
        time.strftime("%Y-%m-%d %H:%M", time.localtime(man_cloud.get("generated_at", 0)))))

    # 3) 对比
    d = sm.compare(man_cloud, man_local)

    if d["in_sync_p1"]:
        lines.append("结论: SYNC_OK P1 一致，无需补齐")
    else:
        lines.append("结论: SYNC_NEEDED P1 差异 %d 项" % len(d["p1"]))
        if d["only_in_a"]:
            lines.append("  仅主库有 %d: %s" % (
                len(d["only_in_a"]), ", ".join(d["only_in_a"])))
        if d["only_in_b"]:
            lines.append("  仅本地有 %d（越权改动，需核查）: %s" % (
                len(d["only_in_b"]), ", ".join(d["only_in_b"])))
        if d["differ"]:
            lines.append("  内容不同 %d: %s" % (
                len(d["differ"]), ", ".join(d["differ"])))

    if d["rounds_diff"]:
        lines.append("  P2 归档滞后 %d 天（允许，不影响正确性）: %s" % (
            len(d["rounds_diff"]), ", ".join(r["day"] for r in d["rounds_diff"])))

    with open(STATUS, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    say("\n".join(lines))
    return 0 if d["in_sync_p1"] else 1


if __name__ == "__main__":
    sys.exit(main())
