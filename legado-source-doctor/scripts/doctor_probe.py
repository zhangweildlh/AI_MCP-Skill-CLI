# -*- coding: utf-8 -*-
"""流水线第 0 步：双服务预检 —— 一条命令确认配置解析与 Web/MCP 可达性。

用法：
  python doctor_probe.py [--config config.json]
输出：配置来源、端点是否生效、两个服务是否可达、外部故障排查提示。
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from doctor_common import load_config, note, probe_services  # noqa: E402


def main():
    p = argparse.ArgumentParser(description="Web/MCP 双服务预检")
    p.add_argument("--config", default=None)
    p.add_argument("--mcp-url", default=None)
    p.add_argument("--mcp-token", default=None)
    p.add_argument("--web-url", default=None)
    args = p.parse_args()

    cfg = load_config(args)
    note("[预检] MCP 端点:", cfg["mcp_url"] or "(未配置)")
    note("[预检] Web 端点:", cfg["web_url"] or "(未配置)")
    note("[预检] 批大小/校验超时:", cfg["batch_size"], cfg["check_timeout"])
    result = probe_services(cfg)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    ok = result["web"]["reachable"] and result["mcp"]["reachable"]
    note("PROBE_RESULT %s" % ("READY" if ok else "NOT_READY"))
    sys.exit(0 if ok else 2)


if __name__ == "__main__":
    main()
