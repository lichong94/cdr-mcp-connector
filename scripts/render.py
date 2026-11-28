# -*- coding: utf-8 -*-
"""按版式 JSON 出稿：python render.py <版式JSON路径>"""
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


async def 主流程(版式路径):
    with open(版式路径, "r", encoding="utf-8") as f:
        规格 = json.load(f)
    参数 = {"spec": json.dumps(规格, ensure_ascii=False)}
    async with streamablehttp_client(地址, headers=头) as (读, 写, _):
        async with ClientSession(读, 写) as 会话:
            await 会话.initialize()
            结果 = await 会话.call_tool("cdr_render_ad", 参数)
            for 块 in 结果.content:
                print(getattr(块, "text", str(块)), flush=True)


if __name__ == "__main__":
    asyncio.run(主流程(sys.argv[1]))
