# -*- coding: utf-8 -*-
"""通用 MCP 调用器：python call.py <工具名> [参数JSON 或 @参数文件路径]"""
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

根目录 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # 脚本在 scripts/ 下，配置在项目根
配置 = json.load(open(os.path.join(根目录, "config.json"), encoding="utf-8"))
地址 = "http://127.0.0.1:%s/mcp" % 配置["port"]
头 = {"Authorization": "Bearer " + 配置["token"]}


def 取参数(原始):
    if not 原始:
        return {}
    if 原始.startswith("@"):
        with open(原始[1:], "r", encoding="utf-8") as f:
            return json.load(f)
    return json.loads(原始)


async def 主流程(工具名, 参数):
    async with streamablehttp_client(地址, headers=头) as (读, 写, _):
        async with ClientSession(读, 写) as 会话:
            await 会话.initialize()
            结果 = await 会话.call_tool(工具名, 参数)
            for 块 in 结果.content:
                文本 = getattr(块, "text", None)
                print(文本 if 文本 is not None else str(块), flush=True)


if __name__ == "__main__":
    asyncio.run(主流程(sys.argv[1], 取参数(sys.argv[2] if len(sys.argv) > 2 else "")))
