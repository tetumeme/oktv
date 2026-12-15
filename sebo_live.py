# -*- coding: utf-8 -*-
"""色播聚合 直播源（FongMi 直播，Python 纯标准库，api 型 liveContent）。

数据源：http://api.hclyz.com:81/mf/json.txt（130 个平台），这里沿用原「色播聚合」的 5 个分组：
  咪狐 jsonmihu.txt / 花蝴蝶 jsonhuahudie.txt / 蜜桃 jsonmitao.txt /
  番茄社区 jsonfanjiashequ.txt / LOVE jsonLOVE.txt
平台 JSON：{"zhubo":[{title,address,img}...]}，address 是
http://<随机域>/live/cx_xxxx.flv?wsSecret=...&wsTime=... 的网宿签名地址（会过期，重载直播即刷新）。
"""
import json
import ssl
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
API = "http://api.hclyz.com:81/mf/"
PLATFORMS = [
    ("咪狐", "jsonmihu.txt"),
    ("花蝴蝶", "jsonhuahudie.txt"),
    ("蜜桃", "jsonmitao.txt"),
    ("番茄社区", "jsonfanjiashequ.txt"),
    ("LOVE", "jsonLOVE.txt"),
]

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def __init__(self):
            pass


class Spider(BaseSpider):
    def __init__(self):
        try:
            BaseSpider.__init__(self)
        except Exception:
            pass
        self._ctx = None

    def getName(self):
        return "SeboLive"

    def init(self, extend=""):
        self._ctx = None

    def _ssl(self):
        if self._ctx is not None:
            return self._ctx
        try:
            c = ssl.create_default_context()
            c.check_hostname = False
            c.verify_mode = ssl.CERT_NONE
            self._ctx = c
        except Exception:
            self._ctx = None
        return self._ctx

    def _get(self, url, timeout=15):
        try:
            req = Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            ctx = self._ssl()
            r = urlopen(req, timeout=timeout, context=ctx) if ctx else urlopen(req, timeout=timeout)
            data = r.read()
            try:
                r.close()
            except Exception:
                pass
            return data
        except Exception:
            return b""

    def _text(self, url, timeout=15):
        return self._get(url, timeout).decode("utf-8", "ignore")

    def liveContent(self, url=""):
        lines = ["#EXTM3U"]
        for gname, fname in PLATFORMS:
            txt = self._text(API + fname)
            if not txt:
                continue
            try:
                j = json.loads(txt)
            except Exception:
                continue
            for v in (j.get("zhubo") or []):
                nm = str(v.get("title") or "").strip()
                u = str(v.get("address") or "").strip()
                img = str(v.get("img") or "")
                if not nm or not u:
                    continue
                lines.append('#EXTINF:-1 tvg-name="%s" tvg-logo="%s" group-title="%s",%s' % (nm, img, gname, nm))
                lines.append(u)
        if len(lines) <= 1:
            return ""
        return "\n".join(lines) + "\n"
