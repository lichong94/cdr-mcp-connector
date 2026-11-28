# -*- coding: utf-8 -*-
"""
自检脚本：MCP 握手 → 列出工具 → 查询 CorelDRAW 状态

用法：
    python scripts/verify.py                     # 默认读 config.json 里的本地地址
    python scripts/verify.py https://你的域名/mcp  # 指定远端地址
"""
import asyncio
import json
import os
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

根目录 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def 读配置():
    路径 = os.path.join(根目录, "config.json")
    if not os.path.exists(路径):
        raise SystemExit("缺少 config.json，请先复制 config.example.json 并填写 token")
    with open(路径, "r", encoding="utf-8") as f:
        return json.load(f)


async def 主流程(地址, 令牌):
    头 = {"Authorization": "Bearer " + 令牌}
    async with streamablehttp_client(地址, headers=头) as (读, 写, _):
        async with ClientSession(读, 写) as 会话:
            初始化 = await 会话.initialize()
            print("服务：%s  版本：%s" % (初始化.serverInfo.name, 初始化.serverInfo.version), flush=True)
            工具 = await 会话.list_tools()
            print("工具数量：%d" % len(工具.tools), flush=True)
            for 一 in 工具.tools:
                print("  - %s：%s" % (一.name, (一.description or "").split("\n")[0][:60]), flush=True)
            状态 = await 会话.call_tool("cdr_status", {})
            print("\n[CorelDRAW 状态]\n%s" % 状态.content[0].text, flush=True)


if __name__ == "__main__":
    配置 = 读配置()
    地址 = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:%s/mcp" % 配置["port"]
    asyncio.run(主流程(地址, 配置["token"]))
