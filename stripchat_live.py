# -*- coding: utf-8 -*-
"""Stripchat 直播源（FongMi 直播，Python 纯标准库）。
流程：liveContent -> 主播列表（API）-> 每台本地代理地址 -> proxy 现取 HLS。
HLS 链路（2026-12 实测）：
  /api/front/v2/models?primaryTag=girls -> username / streamName / isOnline
  /api/front/users/user-ids/{username} -> uid
  edge-hls.doppiocdn.com/hls/{uid}/master/{uid}_auto.m3u8 里 #EXT-X-MOUFLON:PSCH:v2 给 pkey
  再带 ?psch=v2&pkey=...&_HLS_msn=1&_HLS_part=0 拿真 variant
  子 playlist 的 #EXT-X-MOUFLON:URI:<url> 里 token 需 v2 解密（反序 base64 + 与 sha256(key) 异或）
  KEY_MAP 来自 nbtu/Streamlink-Stripchat-Plugin
头像：https://img.doppiocdn.net/thumbs/{unix秒}/{uid}
清晰度：variant 有源画质 / 480p / 240p，用同名频道多条 url（$线路名）给 FongMi 多线路切换
"""
import base64
import hashlib
import json
import re
import ssl
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
SITE = "https://zh.stripchat.com"
CDN = "https://edge-hls.doppiocdn.com"
THUMB = "https://img.doppiocdn.net/thumbs/%d/%s"

KEY_MAP = {
    "Zokee2OhPh9kugh4": "Quean4cai9boJa5a",
    "Zeechoej4aleeshi": "ubahjae7goPoodi6",
    "Ook7quaiNgiyuhai": "EQueeGh2kaewa3ch",
    "Fq6m2TO2ZeBkRPm9": "xb6di1NF9EFXHUwb",
    "GrRncsoByZmsiT6L": "NigHYyOD9l4rvAEb",
    "1Dzcc6OjP73LKbtI": "Y64UVwX5RrIWnOLp",
    "N2oLovTIXb0o28Uj": "ABE7Sj8jh3oPM2ae",
    "NTK9aqcLmNFMWrpQ": "tOcYOap4Ty1l9Jzb",
    "7uUnbD0jMCB9GH32": "lzCQ6QBTnLpB0zMF",
    "Ohi7eTRBpkAuML0l": "kExe29N2sLFrHGqu",
    "OLzu7QlySkG2fVRn": "CsovScFH9VirSJ4Z",
}
FALLBACK_PKEY = "Fq6m2TO2ZeBkRPm9"
CATS = [("girls", "女主播"), ("couples", "情侣"), ("trans", "跨性别"), ("boys", "男主播")]
QUALITIES = [("src", "源画质"), ("480p", "480p"), ("240p", "240p")]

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
        return "StripchatLive"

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
            req = Request(url, headers={"User-Agent": UA, "Referer": SITE + "/", "Accept": "*/*"})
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

    def _models(self, tag, limit=40):
        txt = self._text(SITE + "/api/front/v2/models?primaryTag=%s&limit=%d&offset=0" % (tag, limit))
        try:
            j = json.loads(txt)
        except Exception:
            return []
        out = []
        for b in (j.get("blocks") or []):
            for m in (b.get("models") or []):
                if isinstance(m, dict) and m.get("isOnline"):
                    out.append(m)
        return out

    def liveContent(self, url=""):
        lines = ["#EXTM3U"]
        ts = int(time.time())
        for tag, title in CATS:
            try:
                models = self._models(tag, 40)
            except Exception:
                models = []
            for m in models:
                u = str(m.get("username") or "").strip()
                sn = str(m.get("streamName") or "").strip()
                if not u or not sn:
                    continue
                logo = THUMB % (ts, sn)
                for q, label in QUALITIES:
                    pu = ""
                    try:
                        pu = self.proxyUrl({"u": sn, "q": q, "n": u})
                    except Exception:
                        pu = ""
                    if not pu:
                        continue
                    lines.append('#EXTINF:-1 tvg-name="%s" tvg-logo="%s" group-title="%s",%s' % (u, logo, title, u))
                    lines.append(pu + "$" + label)
        if len(lines) <= 1:
            return ""
        return "\n".join(lines) + "\n"

    @staticmethod
    def _dec(tok, key):
        s = tok[::-1]
        s += "=" * ((4 - len(s) % 4) % 4)
        try:
            data = base64.b64decode(s)
        except Exception:
            return tok
        kh = hashlib.sha256(key.encode("utf-8")).digest()
        b = bytes(x ^ kh[i % 32] for i, x in enumerate(data))
        try:
            return b.decode("utf-8")
        except Exception:
            return tok

    def _variant(self, m2, q):
        lines = m2.splitlines()
        vs = []
        for i in range(len(lines)):
            ln = lines[i]
            if not ln.startswith("#EXT-X-STREAM-INF:"):
                continue
            bwm = re.search(r"BANDWIDTH=(\d+)", ln)
            bw = int(bwm.group(1)) if bwm else 0
            resm = re.search(r"RESOLUTION=(\d+x\d+)", ln)
            res = resm.group(1) if resm else ""
            namem = re.search(r'NAME="([^"]+)"', ln)
            nm = namem.group(1) if namem else ""
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines):
                vs.append({"bw": bw, "res": res, "name": nm, "url": lines[j].strip()})
        if not vs:
            return ""
        vs.sort(key=lambda v: v["bw"], reverse=True)
        if q and q != "src":
            want = q.replace("p", "")
            for v in vs:
                if want in v["res"] or v["name"].replace("p", "") == want:
                    return v["url"]
        return vs[0]["url"]

    def _playlist(self, uid, q="src"):
        base = CDN + "/hls/%s/master/%s_auto.m3u8" % (uid, uid)
        m = self._text(base)
        if not m:
            return ""
        mm = re.search(r"#EXT-X-MOUFLON:PSCH:v2:([^\s,]+)", m)
        pk = mm.group(1) if mm else FALLBACK_PKEY
        if pk not in KEY_MAP:
            pk = FALLBACK_PKEY
        m2 = self._text(base + "?psch=v2&pkey=" + quote(pk) + "&_HLS_msn=1&_HLS_part=0")
        best = self._variant(m2, q)
        if not best:
            return ""
        pl = self._text(best)
        if not pl:
            return ""
        return self._rewrite(pl, pk, uid)

    def _rewrite(self, pl, pk, uid):
        key = KEY_MAP.get(pk, KEY_MAP[FALLBACK_PKEY])
        out = []
        lines = pl.splitlines()
        i = 0
        while i < len(lines):
            ln = lines[i]
            if ln.startswith("#EXT-X-MOUFLON:URI:"):
                uri = ln[len("#EXT-X-MOUFLON:URI:"):]
                mm = re.search(r"_([A-Za-z0-9+/=]{10,})", uri)
                real = uri
                if mm:
                    tok = mm.group(1)
                    real = uri.replace(tok, self._dec(tok, key))
                pu = real
                try:
                    seg = base64.urlsafe_b64encode(real.encode("utf-8")).decode("ascii").rstrip("=")
                    pu = self.proxyUrl({"u": uid, "seg": seg})
                except Exception:
                    pu = real
                out.append(pu)
                i += 2
                continue
            out.append(ln)
            i += 1
        return "\n".join(out) + "\n"

    def proxy(self, params):
        try:
            seg = params.get("seg") or ""
            if seg:
                pad = "=" * ((4 - len(seg) % 4) % 4)
                try:
                    url = base64.urlsafe_b64decode(seg + pad).decode("utf-8")
                except Exception:
                    return [400, "text/plain", b"bad seg", {}]
                data = self._get(url, 20)
                if not data:
                    return [502, "text/plain", b"seg fail", {}]
                return [200, "video/mp4", data, {}]
            uid = str(params.get("u") or "")
            if not uid:
                return [400, "text/plain", b"no uid", {}]
            q = str(params.get("q") or "src")
            txt = self._playlist(uid, q)
            if not txt:
                return [502, "text/plain", b"no playlist", {}]
            return [200, "application/vnd.apple.mpegurl", txt.encode("utf-8"), {}]
        except Exception as e:
            return [500, "text/plain", str(e).encode("utf-8", "ignore"), {}]
