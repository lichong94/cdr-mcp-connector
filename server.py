# -*- coding: utf-8 -*-
"""
CorelDRAW MCP 连接器服务
========================
- 传输：Streamable HTTP，端点 /mcp
- 鉴权：Authorization: Bearer <token>，也兼容 ?token=<token>
- 健康检查：/health
"""

import json
import os
import secrets
import sys
import time
import traceback

import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

根目录 = os.path.dirname(os.path.abspath(__file__))
配置路径 = os.path.join(根目录, "config.json")
日志路径 = os.path.join(根目录, "logs", "server.log")
sys.path.insert(0, 根目录)

os.makedirs(os.path.dirname(日志路径), exist_ok=True)


def 写日志(内容):
    行 = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), 内容)
    print(行, flush=True)
    try:
        with open(日志路径, "a", encoding="utf-8") as f:
            f.write(行 + "\n")
    except Exception:
        pass


def 载入配置():
    if os.path.exists(配置路径):
        try:
            with open(配置路径, "r", encoding="utf-8") as f:
                配置 = json.load(f)
            if 配置.get("token"):
                return 配置
        except Exception:
            pass
    配置 = {
        "port": 18500,
        "token": secrets.token_urlsafe(24),
        "output_dir": os.path.join(根目录, "output"),
    }
    with open(配置路径, "w", encoding="utf-8") as f:
        json.dump(配置, f, ensure_ascii=False, indent=2)
    return 配置


配置 = 载入配置()

from cdr_core import Cdr引擎  # noqa: E402

引擎 = Cdr引擎(配置["output_dir"])
服务 = FastMCP(
    "CorelDRAW 设计连接器",
    host="127.0.0.1",
    port=int(配置["port"]),
    # 允许经反向代理进来的域名，避免 DNS 重绑定保护拦截；访问仍由令牌鉴权兜底
    # 公网部署时把 "你的域名" 换成实际域名
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[
            "127.0.0.1:*", "localhost:*", "[::1]:*",
        ],
        allowed_origins=["*"],
    ),
)


def 转JSON(值):
    return json.dumps(值, ensure_ascii=False, indent=2)


def 安全调用(函数, *参数, **关键字):
    try:
        return 转JSON({"成功": True, "数据": 函数(*参数, **关键字)})
    except Exception as 异常:
        写日志("调用失败 %s: %s" % (函数.__name__, traceback.format_exc()))
        return 转JSON({"成功": False, "错误": str(异常)})


# ------------------------------------------------------------------ 工具定义
@服务.tool()
def cdr_status() -> str:
    """查看 CorelDRAW 连接状态、当前文档尺寸、页数与图形数量。用于确认连接器是否正常。"""
    return 安全调用(引擎.状态)


@服务.tool()
def cdr_new_document(width: float, height: float, unit: str = "mm", dpi: int = 300) -> str:
    """新建一张 CorelDRAW 文档。width/height 为版面尺寸，unit 支持 mm、cm、in、px、pt，dpi 为导出分辨率。"""
    return 安全调用(引擎.新建, width, height, unit, dpi)


@服务.tool()
def cdr_add_rect(x: float, y: float, w: float, h: float, fill: str = "#FFFFFF",
                 radius: float = 0, stroke: str = "", stroke_width: float = 0) -> str:
    """在当前文档添加矩形。坐标以版面左上角为原点、y 轴向下；fill 支持 #RRGGBB 或 cmyk(c,m,y,k)，radius 为圆角半径。"""
    描边 = stroke or None
    return 安全调用(引擎.矩形, x, y, w, h, fill, radius, 描边, stroke_width)


@服务.tool()
def cdr_add_ellipse(x: float, y: float, w: float, h: float, fill: str = "#FFFFFF") -> str:
    """在当前文档添加椭圆或圆形，坐标以版面左上角为原点、y 轴向下。"""
    return 安全调用(引擎.椭圆, x, y, w, h, fill)


@服务.tool()
def cdr_add_text(text: str, x: float, y: float, size: float = 12,
                 font: str = "微软雅黑", color: str = "#FFFFFF", bold: bool = False) -> str:
    """在当前文档添加美术字。x/y 是文字顶部所在位置（左上角原点、y 向下），size 为磅值字号。"""
    return 安全调用(引擎.文字, text, x, y, size, font, color, bold)


@服务.tool()
def cdr_add_image(path: str, x: float, y: float, w: float = 0, h: float = 0) -> str:
    """把本地图片置入当前文档并缩放定位。path 为本机绝对路径，w/h 为 0 时按原图尺寸。"""
    return 安全调用(引擎.图片, path, x, y, w, h)


@服务.tool()
def cdr_export(name: str = "广告稿", formats: str = "png,pdf,cdr", dpi: int = 300) -> str:
    """把当前文档导出成品，formats 支持 png、jpg、tiff、pdf、cdr，多个用逗号分隔。返回各文件的绝对路径。"""
    格式 = [x.strip() for x in str(formats).replace("，", ",").split(",") if x.strip()]
    return 安全调用(引擎.导出, 名字=name, 格式=格式, dpi=dpi)


@服务.tool()
def cdr_save(path: str) -> str:
    """把当前文档保存为指定路径的 CDR 源文件。"""
    return 安全调用(引擎.保存, path)


@服务.tool()
def cdr_list_fonts(keyword: str = "") -> str:
    """列出本机 CorelDRAW 可用字体，可按关键字过滤，用于排版前确认字体是否安装。"""
    return 安全调用(引擎.字体, keyword)


@服务.tool()
def cdr_render_ad(spec: str) -> str:
    """
    按 JSON 版式规格一次性渲染整张广告并导出成品，是最高效的出稿入口。

    spec 示例：
    {
      "page": {"width": 200, "height": 200, "unit": "mm", "dpi": 300},
      "background": "#1A1A1A",
      "elements": [
        {"type": "rect", "x": 0, "y": 0, "w": 200, "h": 34, "fill": "#FF7A1A"},
        {"type": "text", "text": "主标题", "x": 20, "y": 60, "size": 40, "font": "微软雅黑", "color": "#FFFFFF", "bold": true},
        {"type": "ellipse", "x": 130, "y": 150, "w": 40, "h": 40, "fill": "#FF7A1A"},
        {"type": "image", "path": "C:/logo.png", "x": 10, "y": 10, "w": 40, "h": 40}
      ],
      "export": {"formats": ["png", "pdf", "cdr"], "dpi": 300, "name": "活动海报"}
    }
    坐标以版面左上角为原点、y 轴向下；颜色支持 #RRGGBB 或 cmyk(c,m,y,k)。
    """
    try:
        规格 = json.loads(spec) if isinstance(spec, str) else spec
    except Exception as 异常:
        return 转JSON({"成功": False, "错误": "版式 JSON 解析失败：%s" % 异常})
    return 安全调用(引擎.渲染, 规格)


# ------------------------------------------------------------------ 鉴权中间件
class 鉴权中间件:
    def __init__(self, 应用, 令牌):
        self.应用 = 应用
        self.令牌 = 令牌

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.应用(scope, receive, send)
        路径 = scope.get("path", "")
        if 路径 == "/health":
            响应 = JSONResponse({"状态": "ok", "服务": "CorelDRAW 设计连接器", "端口": int(配置["port"])})
            return await 响应(scope, receive, send)
        if 路径 == "/":
            return await self.应用(scope, receive, send)

        头 = dict(scope.get("headers") or [])
        授权 = 头.get(b"authorization", b"").decode("latin-1")
        带令牌 = 授权.startswith("Bearer ") and 授权[7:].strip() == self.令牌
        if not 带令牌:
            查询 = (scope.get("query_string") or b"").decode("latin-1")
            for 段 in 查询.split("&"):
                if 段.startswith("token=") and 段[6:] == self.令牌:
                    带令牌 = True
                    break
        if not 带令牌:
            响应 = JSONResponse({"错误": "未授权，请在 Authorization 头携带 Bearer 令牌"}, status_code=401)
            return await 响应(scope, receive, send)
        return await self.应用(scope, receive, send)


def 创建应用():
    应用 = 服务.streamable_http_app()
    return 鉴权中间件(应用, 配置["token"])


if __name__ == "__main__":
    写日志("服务启动，端口 %s" % 配置["port"])
    uvicorn.run(创建应用(), host="127.0.0.1", port=int(配置["port"]), log_level="info")
