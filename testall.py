# -*- coding: utf-8 -*-
"""测试全字段源 v1 — 把 FongMi 能显示的字段全填上，用来挑哪些保留/修改。

封面（列表卡片）可填：vod_name / vod_pic / vod_remarks / vod_year
详情+播放页可填：vod_name / vod_pic / type_name / vod_year / vod_area /
  vod_actor / vod_director / vod_content / vod_remarks /
  vod_play_from / vod_play_url / 多画质 / artwork / desc / skips / subs
"""

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def __init__(self):
            pass

PIC1 = "https://aliyun.cctv05.com/i/a1002699.jpg"
PIC2 = "https://23.225.11.173:8443/video/m3u8/2026/12/17/e75430a2/vod.jpg"
STREAM = "https://t0.97img.com/a1002699/a.m3u8"
SRT = "https://raw.githubusercontent.com/tetumeme/oktv/main/test.srt"
UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/128.0.0.0 Mobile Safari/537.36")


class Spider(BaseSpider):
    def __init__(self):
        try:
            BaseSpider.__init__(self)
        except Exception:
            pass

    def getName(self):
        return "测试全字段"

    def init(self, extend=""):
        pass

    def _items(self):
        return [
            {"vod_id": "t1",
             "vod_name": "① 封面全字段：名称+封面+备注+年份",
             "vod_pic": PIC1,
             "vod_remarks": "1:23:45 · 有码",
             "vod_year": "2026"},
            {"vod_id": "t2",
             "vod_name": "② 只有名称+封面（无备注、无年份）",
             "vod_pic": PIC1,
             "vod_remarks": "",
             "vod_year": ""},
            {"vod_id": "t3",
             "vod_name": "③ 超长标题：标题特别特别特别特别特别特别特别特别特别特别特别特别长会不会被截断呢",
             "vod_pic": PIC2,
             "vod_remarks": "备注也特别特别特别特别特别特别长",
             "vod_year": "2026"},
            {"vod_id": "t4",
             "vod_name": "④ 没有封面图（看占位）",
             "vod_pic": "",
             "vod_remarks": "",
             "vod_year": ""},
            {"vod_id": "t5",
             "vod_name": "⑤ 只有备注没有年份",
             "vod_pic": PIC1,
             "vod_remarks": "只有 remarks（无 year）",
             "vod_year": ""},
            {"vod_id": "t6",
             "vod_name": "⑥ 年份只写 2 位看看会不会显示",
             "vod_pic": PIC1,
             "vod_remarks": "",
             "vod_year": "26"},
        ]

    def homeContent(self, filter=None):
        return {"class": [{"type_id": "all", "type_name": "封面字段测试"}]}

    def homeVideoContent(self):
        return {"list": self._items()}

    def categoryContent(self, tid, pg="1", filter=None, extend=None):
        return {"page": 1, "pagecount": 1, "limit": 20, "list": self._items()}

    def searchContent(self, key, quick=False, pg="1"):
        return {"page": 1, "pagecount": 1, "limit": 20, "list": self._items()}

    def detailContent(self, ids):
        return {"list": [{
            "vod_id": "t1",
            "vod_name": "【vod_name】测试片名（标题）",
            "vod_pic": PIC2,
            "type_name": "【type_name】类型",
            "vod_year": "2026",
            "vod_area": "【vod_area】地区",
            "vod_actor": "【vod_actor】演员一 / 演员二",
            "vod_director": "【vod_director】导演",
            "vod_remarks": "【vod_remarks】备注 1:23:45 · 有码",
            "vod_content": "【vod_content】这里是简介正文第一段。这里可以放剧情介绍、演员信息等所有长文本。",
            "vod_play_from": "线路A（全字段）$$$线路B（只有一集）",
            "vod_play_url": "第1集$t1a1#第2集$t1a2#第3集$t1a3$$$正片$t1b1",
        }]}

    def playerContent(self, flag, id, vipFlags=None):
        return {
            "parse": 0,
            "jx": 0,
            "playUrl": "",
            "url": {
                "values": [
                    {"n": "1080p 超清", "v": STREAM},
                    {"n": "720p 高清", "v": STREAM},
                    {"n": "480p 流畅", "v": STREAM},
                ],
                "position": 0,
            },
            "header": {"User-Agent": UA, "Referer": "https://18md.me/"},
            "artwork": PIC2,
            "desc": "【desc】播放页附加说明文字",
            "skips": [
                {"type": "opening", "start": 0, "end": 5000},
                {"type": "ending", "start": 60000, "end": 65000},
            ],
            "subs": [
                {"url": SRT, "name": "测试字幕", "lang": "zh", "format": "srt"},
            ],
        }

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass
