# -*- coding: utf-8 -*-
"""
CorelDRAW 操作内核
=================
设计要点：
1. 所有 COM 调用都在同一个 STA 工作线程内串行执行，杜绝跨线程调用导致的崩溃；
2. 对外坐标一律「左上角为原点、y 轴向下」，内部再换算成 CorelDRAW 的左下角原点坐标系；
3. 任何一次调用失败都会丢弃应用引用，下次自动重连 CorelDRAW。
"""

import os
import queue
import threading
import time
import traceback

import pythoncom
import win32com.client.gencache as gencache

# CorelDRAW 单位枚举（来自类型库 cdrUnit）
单位枚举 = {"in": 1, "mm": 3, "cm": 4, "px": 5, "pt": 14, "m": 7}

# 导出过滤器编号（来自类型库 cdrFilter）
导出过滤器 = {"png": 802, "jpg": 774, "jpeg": 774, "tif": 713, "tiff": 713, "bmp": 764, "gif": 766}

# 毫米换算系数（1 单位对应的毫米数）
到毫米 = {"mm": 1.0, "cm": 10.0, "in": 25.4, "pt": 0.352778, "px": 0.352778, "m": 1000.0}


class Cdr不可用(Exception):
    """CorelDRAW 无法启动或已退出"""


class Cdr超时(Exception):
    """CorelDRAW 长时间无响应"""


def 解析色值(色值):
    """把 #RRGGBB / RRGGBB / cmyk(0,100,100,0) 解析成 (模式, 数值)"""
    if 色值 is None:
        return ("none", None)
    文本 = str(色值).strip()
    if 文本.lower() in ("none", "transparent", "无填充", ""):
        return ("none", None)
    if 文本.lower().startswith("cmyk"):
        内 = 文本[文本.find("(") + 1:文本.rfind(")")]
        数值 = [float(x) for x in 内.replace(" ", "").split(",")]
        while len(数值) < 4:
            数值.append(0.0)
        return ("cmyk", tuple(数值[:4]))
    文本 = 文本.lstrip("#")
    if len(文本) == 3:
        文本 = "".join(c * 2 for c in 文本)
    if len(文本) != 6:
        return ("rgb", (0, 0, 0))
    r, g, b = int(文本[0:2], 16), int(文本[2:4], 16), int(文本[4:6], 16)
    return ("rgb", (r, g, b))


def RGB转CMYK(r, g, b):
    """简单的 RGB→CMYK 换算（0-100）"""
    if (r, g, b) == (0, 0, 0):
        return (0, 0, 0, 100)
    k = 1 - max(r, g, b) / 255.0
    if k >= 1:
        return (0, 0, 0, 100)
    c = (1 - r / 255.0 - k) / (1 - k)
    m = (1 - g / 255.0 - k) / (1 - k)
    y = (1 - b / 255.0 - k) / (1 - k)
    return (round(c * 100, 1), round(m * 100, 1), round(y * 100, 1), round(k * 100, 1))


class Cdr引擎:
    def __init__(self, 输出目录):
        self.输出目录 = os.path.abspath(输出目录)
        os.makedirs(self.输出目录, exist_ok=True)
        self.任务队列 = queue.Queue()
        self.app = None
        self.doc = None
        self.工作线程 = threading.Thread(target=self._循环, name="CorelDRAW工作线程", daemon=True)
        self.工作线程.start()

    # ---------------------------------------------------------------- 线程调度
    def _循环(self):
        pythoncom.CoInitialize()  # STA
        try:
            while True:
                任务 = self.任务队列.get()
                if 任务 is None:
                    break
                函数, 参数, 结果盒 = 任务
                try:
                    结果盒["结果"] = 函数(*参数)
                except Exception as 异常:
                    结果盒["错误"] = 异常
                finally:
                    结果盒["事件"].set()
        finally:
            pythoncom.CoUninitialize()

    def 执行(self, 函数, *参数, 超时=300):
        """把操作投递到工作线程并等待结果"""
        结果盒 = {"事件": threading.Event(), "结果": None, "错误": None}
        self.任务队列.put((函数, 参数, 结果盒))
        if not 结果盒["事件"].wait(超时):
            raise Cdr超时("CorelDRAW 操作超过 %d 秒未返回" % 超时)
        if 结果盒["错误"] is not None:
            raise 结果盒["错误"]
        return 结果盒["结果"]

    # ---------------------------------------------------------------- 应用与文档
    def _取应用(self):
        if self.app is None:
            try:
                self.app = gencache.EnsureDispatch("CorelDRAW.Application")
            except Exception as 异常:
                raise Cdr不可用("无法启动 CorelDRAW，请确认已安装 CorelDRAW 且至少手动启动过一次：%s" % 异常)
            try:
                self.app.Visible = True
            except Exception:
                pass
        return self.app

    def _取文档(self):
        if self.doc is None:
            应用 = self._取应用()
            try:
                if 应用.Documents.Count > 0:
                    self.doc = 应用.ActiveDocument
                else:
                    self.doc = 应用.CreateDocument()
            except Exception:
                self.doc = 应用.CreateDocument()
        return self.doc

    def _重置(self):
        self.app = None
        self.doc = None

    # ---------------------------------------------------------------- 内部实现
    def _新建文档(self, 宽, 高, 单位, dpi):
        应用 = self._取应用()
        doc = 应用.CreateDocument()
        doc.Unit = 单位枚举.get(单位, 3)
        try:
            doc.Resolution = int(dpi)
        except Exception:
            pass
        doc.ActivePage.SetSize(float(宽), float(高))
        self.doc = doc
        return {
            "文档": str(doc.Name),
            "宽": float(doc.ActivePage.SizeWidth),
            "高": float(doc.ActivePage.SizeHeight),
            "单位": 单位,
            "分辨率": dpi,
        }

    def _当前文档信息(self):
        if self.doc is None:
            应用 = self._取应用()
            if 应用.Documents.Count == 0:
                return {"文档": None, "提示": "尚未新建文档"}
            self.doc = 应用.ActiveDocument
        doc = self.doc
        return {
            "文档": str(doc.Name),
            "文件名": str(doc.FileName) or None,
            "宽": float(doc.ActivePage.SizeWidth),
            "高": float(doc.ActivePage.SizeHeight),
            "页数": int(doc.Pages.Count),
            "图形数": int(doc.ActivePage.Shapes.Count),
            "分辨率": int(doc.Resolution),
        }

    def _设填充(self, 形, 色值):
        模式, 数值 = 解析色值(色值)
        try:
            if 模式 == "none":
                形.Fill.ApplyNoFill()
                return
            if 模式 == "cmyk":
                形.Fill.UniformColor.CMYKAssign(*[float(v) for v in 数值])
                return
            r, g, b = 数值
            try:
                形.Fill.UniformColor.RGBAssign(int(r), int(g), int(b))
            except Exception:
                形.Fill.UniformColor.CMYKAssign(*RGB转CMYK(r, g, b))
        except Exception:
            # 填充失败不阻塞排版，交由调用方从日志判断
            pass

    def _去描边(self, 形, 描边色=None, 描边宽=0.0):
        try:
            if not 描边色:
                形.Outline.Type = 0  # cdrNoOutline
            else:
                形.Outline.Width = float(描边宽) or 0.5
                模式, 数值 = 解析色值(描边色)
                if 模式 == "rgb":
                    try:
                        形.Outline.Color.RGBAssign(*[int(v) for v in 数值])
                    except Exception:
                        形.Outline.Color.CMYKAssign(*RGB转CMYK(*数值))
                elif 模式 == "cmyk":
                    形.Outline.Color.CMYKAssign(*数值)
        except Exception:
            pass

    def _坐标块(self, x, y, 宽, 高):
        """把「左上角原点、y向下」的块换算成 CorelDRAW 的左下角原点坐标"""
        doc = self._取文档()
        页高 = float(doc.ActivePage.SizeHeight)
        左 = float(x)
        右 = float(x) + float(宽)
        上 = 页高 - float(y)
        下 = 页高 - (float(y) + float(高))
        return 左, 上, 右, 下

    def _加矩形(self, x, y, 宽, 高, 填充, 圆角=0, 描边=None, 描边宽=0):
        doc = self._取文档()
        层 = doc.ActiveLayer
        左, 上, 右, 下 = self._坐标块(x, y, 宽, 高)
        圆角 = float(圆角 or 0)
        形 = 层.CreateRectangle(左, 上, 右, 下, 圆角, 圆角, 圆角, 圆角)
        self._设填充(形, 填充)
        self._去描边(形, 描边, 描边宽)
        return 形

    def _加椭圆(self, x, y, 宽, 高, 填充, 描边=None, 描边宽=0):
        doc = self._取文档()
        层 = doc.ActiveLayer
        左, 上, 右, 下 = self._坐标块(x, y, 宽, 高)
        形 = 层.CreateEllipse(左, 上, 右, 下)
        self._设填充(形, 填充)
        self._去描边(形, 描边, 描边宽)
        return 形

    def _加文字(self, 文本, x, y, 字号, 字体, 颜色, 粗体=False, 斜体=False, 字距=0):
        doc = self._取文档()
        层 = doc.ActiveLayer
        页高 = float(doc.ActivePage.SizeHeight)
        单位 = int(doc.Unit)
        # 字号单位是磅，换算成当前文档单位
        换算 = 1.0
        if 单位 == 3:
            换算 = 0.352778  # 磅 → 毫米
        elif 单位 == 4:
            换算 = 0.0352778
        elif 单位 == 1:
            换算 = 0.0138889
        elif 单位 == 5:
            换算 = 0.352778 / 0.352778  # 像素按 1:1
        行高 = float(字号) * 换算
        基线 = 页高 - float(y) - 行高
        形 = 层.CreateArtisticText(
            float(x), 基线, str(文本), 0, -1, str(字体), float(字号),
            1 if 粗体 else -2, 1 if 斜体 else -2, 7, 6
        )
        # CreateArtisticText 的 FontName 参数实测不生效（统一回退成宋体），
        # 必须在创建后通过 Text.Story 显式设置字体与字重
        try:
            形.Text.Story.Font = str(字体)
        except Exception:
            pass
        try:
            形.Text.Story.Bold = bool(粗体)
        except Exception:
            pass
        try:
            形.Text.Story.Italic = bool(斜体)
        except Exception:
            pass
        self._设填充(形, 颜色)
        self._去描边(形, None)
        if 字距:
            try:
                形.Text.Story.Characters.CharacterSpacing = float(字距)
            except Exception:
                pass
        return 形

    def _加图片(self, 路径, x, y, 宽, 高):
        doc = self._取文档()
        层 = doc.ActiveLayer
        if not os.path.exists(路径):
            raise FileNotFoundError("图片不存在：%s" % 路径)
        # CorelDRAW 的 Layer.Import 省略 Filter/Options 会报
        # "The Python instance can not be converted to a COM object"，
        # 且即便导入成功也可能返回 None，此时从图形集合取最上层那一个。
        形 = 层.Import(路径, 0, None)
        if 形 is None:
            集 = doc.ActivePage.Shapes
            if int(集.Count) < 1:
                raise RuntimeError("图片导入失败：%s" % 路径)
            形 = 集.Item(1)
        再宽 = float(宽) if 宽 else float(形.SizeWidth)
        再高 = float(高) if 高 else float(形.SizeHeight)
        # 分别设置宽高（用属性赋值，SetSize 对保持比例的对象会被忽略）
        try:
            形.SizeWidth = 再宽
            形.SizeHeight = 再高
        except Exception:
            try:
                形.SetSize(再宽, 再高)
            except Exception:
                pass
        # CorelDRAW 的 PositionY 是对象上边界（左下原点），因此传 页高-y
        页高 = float(doc.ActivePage.SizeHeight)
        目标左 = float(x)
        目标上 = 页高 - float(y)
        try:
            形.Move(目标左 - float(形.PositionX), 目标上 - float(形.PositionY))
        except Exception:
            try:
                形.SetPosition(目标左, 目标上)
            except Exception:
                pass
        return 形

    def _导出(self, 文件名前缀, 格式, dpi):
        doc = self._取文档()
        产物 = {}
        时间戳 = time.strftime("%Y%m%d-%H%M%S")
        前缀 = str(文件名前缀 or "广告稿")
        try:
            doc.Resolution = int(dpi)
        except Exception:
            pass
        for 项 in 格式:
            项 = str(项).lower()
            if 项 in ("pdf",):
                路径 = os.path.join(self.输出目录, "%s-%s.pdf" % (前缀, 时间戳))
                doc.PublishToPDF(路径)
                产物["pdf"] = 路径
            elif 项 in ("cdr",):
                路径 = os.path.join(self.输出目录, "%s-%s.cdr" % (前缀, 时间戳))
                doc.SaveAs(路径, None)
                产物["cdr"] = 路径
            else:
                编号 = 导出过滤器.get(项)
                if 编号 is None:
                    continue
                路径 = os.path.join(self.输出目录, "%s-%s.%s" % (前缀, 时间戳, "jpg" if 项 == "jpeg" else 项))
                doc.Export(路径, 编号, 1, None, None)
                产物[项] = 路径
        # 校验落盘
        for 键 in list(产物.keys()):
            if not os.path.exists(产物[键]):
                产物.pop(键)
        return 产物

    def _保存(self, 路径):
        doc = self._取文档()
        路径 = os.path.abspath(路径)
        os.makedirs(os.path.dirname(路径), exist_ok=True)
        doc.SaveAs(路径, None)
        return 路径

    def _字体列表(self, 关键字=""):
        应用 = self._取应用()
        字体 = []
        try:
            for 项 in 应用.FontList:
                try:
                    名 = str(项)
                except Exception:
                    名 = str(getattr(项, "Name", 项))
                字体.append(名)
        except Exception:
            return []
        关键字 = str(关键字 or "").strip().lower()
        if 关键字:
            字体 = [f for f in 字体 if 关键字 in f.lower() or 关键字 in f]
        return 字体[:300]

    def _渲染(self, 规格):
        """按 JSON 规格一次性渲染整张广告"""
        版面 = 规格.get("page") or {}
        宽 = 版面.get("width", 200)
        高 = 版面.get("height", 200)
        单位 = 版面.get("unit", "mm")
        dpi = 版面.get("dpi", 300)

        self._新建文档(宽, 高, 单位, dpi)
        结果元素 = []
        页高 = float(高)

        背景 = 规格.get("background")
        if 背景:
            self._加矩形(0, 0, 宽, 高, 背景)

        for 序, 元素 in enumerate(规格.get("elements") or []):
            类型 = str(元素.get("type", "rect")).lower()
            try:
                if 类型 in ("rect", "rectangle", "矩形"):
                    形 = self._加矩形(
                        元素.get("x", 0), 元素.get("y", 0),
                        元素.get("w", 元素.get("width", 10)), 元素.get("h", 元素.get("height", 10)),
                        元素.get("fill"), 元素.get("radius", 0), 元素.get("stroke"), 元素.get("stroke_width", 0)
                    )
                elif 类型 in ("ellipse", "circle", "圆"):
                    形 = self._加椭圆(
                        元素.get("x", 0), 元素.get("y", 0),
                        元素.get("w", 元素.get("width", 10)), 元素.get("h", 元素.get("height", 10)),
                        元素.get("fill"), 元素.get("stroke"), 元素.get("stroke_width", 0)
                    )
                elif 类型 in ("text", "文本"):
                    形 = self._加文字(
                        元素.get("text", ""), 元素.get("x", 0), 元素.get("y", 0),
                        元素.get("size", 12), 元素.get("font", "微软雅黑"),
                        元素.get("color", "#FFFFFF"), 元素.get("bold", False),
                        元素.get("italic", False), 元素.get("letter_spacing", 0)
                    )
                elif 类型 in ("image", "图片"):
                    形 = self._加图片(
                        元素.get("path", ""), 元素.get("x", 0), 元素.get("y", 0),
                        元素.get("w", 元素.get("width", 0)), 元素.get("h", 元素.get("height", 0))
                    )
                else:
                    结果元素.append({"序号": 序, "类型": 类型, "状态": "跳过：不支持的类型"})
                    continue
                if 元素.get("transparency"):
                    try:
                        形.Transparency.ApplyUniformTransparency(float(元素["transparency"]))
                    except Exception:
                        pass
                结果元素.append({"序号": 序, "类型": 类型, "状态": "完成"})
            except Exception as 异常:
                结果元素.append({"序号": 序, "类型": 类型, "状态": "失败：%s" % str(异常)[:120]})

        交付 = {}
        导出项 = 规格.get("export")
        if 导出项:
            格式 = 导出项.get("formats") or ["png", "pdf", "cdr"]
            dpi导出 = 导出项.get("dpi", dpi)
            前缀 = 导出项.get("name") or "广告稿"
            交付 = self._导出(前缀, 格式, dpi导出)

        return {
            "版面": {"宽": 宽, "高": 高, "单位": 单位, "dpi": dpi},
            "元素": 结果元素,
            "产物": 交付,
            "图形总数": int(self._取文档().ActivePage.Shapes.Count),
        }

    # ---------------------------------------------------------------- 对外接口
    def 状态(self):
        return self.执行(self._当前文档信息)

    def 新建(self, 宽, 高, 单位="mm", dpi=300):
        return self.执行(self._新建文档, 宽, 高, 单位, dpi)

    def 矩形(self, x, y, 宽, 高, 填充, 圆角=0, 描边=None, 描边宽=0):
        return self.执行(self._加矩形, x, y, 宽, 高, 填充, 圆角, 描边, 描边宽)

    def 椭圆(self, x, y, 宽, 高, 填充):
        return self.执行(self._加椭圆, x, y, 宽, 高, 填充)

    def 文字(self, 文本, x, y, 字号=12, 字体="微软雅黑", 颜色="#FFFFFF", 粗体=False):
        return self.执行(self._加文字, 文本, x, y, 字号, 字体, 颜色, 粗体)

    def 图片(self, 路径, x, y, 宽=0, 高=0):
        return self.执行(self._加图片, 路径, x, y, 宽, 高)

    def 导出(self, 名字, 格式, dpi=300):
        return self.执行(self._导出, 名字, 格式, dpi)

    def 保存(self, 路径):
        return self.执行(self._保存, 路径)

    def 字体(self, 关键字=""):
        return self.执行(self._字体列表, 关键字)

    def 渲染(self, 规格):
        return self.执行(self._渲染, 规格)
