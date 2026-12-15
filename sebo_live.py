# -*- coding: utf-8 -*-
"""色播聚合 直播源（FongMi 直播，Python 纯标准库，api 型 liveContent）。

上游：http://api.hclyz.com:81/mf/json.txt → pingtai[]（130 个平台，带 title/address）
  每平台：/mf/<address> → {"zhubo":[{title,address,img},...]}
  address = http://.../live/cx_xxxx.flv?wsSecret=...&wsTime=...（网宿签名，会过期）
全部平台每次 liveContent 现抓（线程池 10 并发），失败回退到原来的 5 个平台。
"""
import json
import ssl
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
API = "http://api.hclyz.com:81/mf/"
FALLBACK = [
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

    @staticmethod
    def _clean(s):
        return str(s or "").replace('"', "").replace(",", " ").strip()

    def _platform(self, addr):
        txt = self._text(API + str(addr))
        if not txt:
            return []
        try:
            j = json.loads(txt)
        except Exception:
            return []
        out = []
        for v in (j.get("zhubo") or []):
            nm = self._clean(v.get("title"))
            u = str(v.get("address") or "").strip()
            img = self._clean(v.get("img"))
            if not nm or not u:
                continue
            out.append((nm, u, img))
        return out

    def liveContent(self, url=""):
        plats = []
        txt = self._text(API + "json.txt")
        if txt:
            try:
                j = json.loads(txt)
                for p in (j.get("pingtai") or []):
                    name = self._clean(p.get("title"))
                    addr = str(p.get("address") or "").strip()
                    if name and addr:
                        plats.append((name, addr))
            except Exception:
                plats = []
        if not plats:
            plats = list(FALLBACK)
        addrs = [a for _, a in plats]
        try:
            with ThreadPoolExecutor(max_workers=10) as ex:
                results = list(ex.map(self._platform, addrs))
        except Exception:
            results = []
            for a in addrs:
                results.append(self._platform(a))
        lines = ["#EXTM3U"]
        for (gname, _), res in zip(plats, results):
            for nm, u, img in res:
                lines.append('#EXTINF:-1 tvg-name="%s" tvg-logo="%s" group-title="%s",%s' % (nm, img, gname, nm))
                lines.append(u)
        if len(lines) <= 1:
            return ""
        return "\n".join(lines) + "\n"
