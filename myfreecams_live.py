# -*- coding: utf-8 -*-
"""MyFreeCams 直播源（FongMi 直播，Python 纯标准库，api 型 liveContent + proxy）。
站点：https://app.myfreecams.com （Next.js）
列表：api-edge.myfreecams.com/modelExplorer/room_topic?category=room_topic&...&selection=online|1week|1month
      → result.data[] = {user_id, username, cam_score, ...}，一次可拿 60/30/30 位
详情：GET /{name.lower()} 的 HTML 含 "isBroadcasting":true/false、"server":"1002"、"channel":143563076
      （server/channel 只在主播页 SSR 里，得逐个抓；用线程池并发）
头像：https://img.mfcimg.com/photos2/{uid前3位}/{uid}/avatar.300x300.jpg
播放：https://edgevideo.myfreecams.com/llhls/NxServer/{server}/ngrp:mfc_a_{channel}.f4v_cmaf/playlist_cmaf.m3u8
      master 有 3 档：180p / 360p / 720p，各自相对 chunklist；
      chunklist 里片名/初始化段都是相对路径，走 proxy 重写成绝对 + 代理取片。
分类：group-title = 热门 / 新主播 / 本月新人（FongMi 直播的分组）
清晰度：三档作为同名频道 3 条 url（$720p / $360p / $180p），proxy 按 q 选档。
"""
import base64
import json
import re
import ssl
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
APP = "https://app.myfreecams.com"
EXPLORER = "https://api-edge.myfreecams.com/modelExplorer/room_topic?category=room_topic&full_detail=1&order=cam_score&desc=1&"
EDGE = "https://edgevideo.myfreecams.com/llhls/NxServer/%s/ngrp:mfc_a_%s.f4v_cmaf/playlist_cmaf.m3u8?v=0.6.2"
THUMB = "https://img.mfcimg.com/photos2/%s/%s/avatar.300x300.jpg"
QUALITIES = [("720p", "720p"), ("360p", "360p"), ("180p", "180p")]
GROUPS = [
    ("热门", "selection=online&limit=60"),
    ("新主播", "selection=1week&limit=30"),
    ("本月新人", "selection=1month&limit=30"),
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
        self._prof = {}

    def getName(self):
        return "MyFreeCamsLive"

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
            req = Request(url, headers={
                "User-Agent": UA,
                "Referer": APP + "/",
                "Origin": APP,
                "Accept": "*/*",
            })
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

    def _explore(self, extra):
        txt = self._text(EXPLORER + extra)
        try:
            j = json.loads(txt)
            return ((j.get("result") or {}).get("data")) or []
        except Exception:
            return []

    def _profile(self, slug):
        if slug in self._prof:
            return self._prof[slug]
        page = self._text(APP + "/" + slug)
        res = None
        if page and '"isBroadcasting":true' in page:
            ms = re.search(r'"server":"(\d+)"', page)
            mc = re.search(r'"channel":(\d+)', page)
            if ms and mc:
                res = (ms.group(1), mc.group(1))
        self._prof[slug] = res
        return res

    def liveContent(self, url=""):
        groups = []
        slugs = []
        for gname, q in GROUPS:
            data = self._explore(q)
            items = []
            for it in data:
                uid = str(it.get("user_id") or "")
                nm = str(it.get("username") or "").strip()
                if not uid or not nm:
                    continue
                items.append((uid, nm))
                s = nm.lower()
                if s not in slugs:
                    slugs.append(s)
            if items:
                groups.append((gname, items))
        if not slugs:
            return ""
        try:
            with ThreadPoolExecutor(max_workers=6) as ex:
                list(ex.map(self._profile, slugs))
        except Exception:
            for s in slugs:
                self._profile(s)
        lines = ["#EXTM3U"]
        for gname, items in groups:
            for uid, nm in items:
                p = self._profile(nm.lower())
                if not p:
                    continue
                server, channel = p
                logo = THUMB % (str(uid)[:3], uid)
                for q, label in QUALITIES:
                    pu = ""
                    try:
                        pu = self.proxyUrl({"s": server, "c": channel, "u": uid, "q": q})
                    except Exception:
                        pu = ""
                    if not pu:
                        continue
                    lines.append('#EXTINF:-1 tvg-name="%s" tvg-logo="%s" group-title="%s",%s' % (nm, logo, gname, nm))
                    lines.append(pu + "$" + label)
        if len(lines) <= 1:
            return ""
        return "\n".join(lines) + "\n"

    def _px(self, absurl):
        try:
            seg = base64.urlsafe_b64encode(absurl.encode("utf-8")).decode("ascii").rstrip("=")
            return self.proxyUrl({"seg": seg})
        except Exception:
            return absurl

    def _chunklist(self, server, channel, q):
        master = EDGE % (server, channel)
        mt = self._text(master)
        if not mt:
            return ""
        lines = mt.splitlines()
        variants = []
        i = 0
        while i < len(lines):
            ln = lines[i]
            if ln.startswith("#EXT-X-STREAM-INF"):
                mname = re.search(r'NAME="([^"]+)"', ln)
                nm = mname.group(1) if mname else ""
                j = i + 1
                while j < len(lines) and not lines[j].strip():
                    j += 1
                if j < len(lines):
                    variants.append({"name": nm, "url": lines[j].strip()})
            i += 1
        if not variants:
            return ""
        pick = variants[0]
        for v in variants:
            if q and v["name"].startswith(q):
                pick = v
                break
        else:
            best = None
            for v in variants:
                if v["name"].startswith("720p"):
                    best = v
            if best:
                pick = best
        chunk = urljoin(master, pick["url"])
        ct = self._text(chunk)
        if not ct:
            return ""
        out = []
        for ln in ct.splitlines():
            if ln.startswith("#"):
                ln = re.sub(r'URI="([^"]+)"', lambda m: 'URI="%s"' % self._px(urljoin(chunk, m.group(1))), ln)
                out.append(ln)
            elif ln.strip():
                out.append(self._px(urljoin(chunk, ln.strip())))
            else:
                out.append(ln)
        return "\n".join(out) + "\n"

    def proxy(self, params):
        try:
            seg = params.get("seg") or ""
            if seg:
                pad = "=" * ((4 - len(seg) % 4) % 4)
                try:
                    u = base64.urlsafe_b64decode(seg + pad).decode("utf-8")
                except Exception:
                    return [400, "text/plain", b"bad seg", {}]
                data = self._get(u, 20)
                if not data:
                    return [502, "text/plain", b"seg fail", {}]
                return [200, "video/mp4", data, {}]
            server = str(params.get("s") or "")
            channel = str(params.get("c") or "")
            if not server or not channel:
                return [400, "text/plain", b"no s/c", {}]
            q = str(params.get("q") or "720p")
            txt = self._chunklist(server, channel, q)
            if not txt:
                return [502, "text/plain", b"no playlist", {}]
            return [200, "application/vnd.apple.mpegurl", txt.encode("utf-8"), {}]
        except Exception as e:
            return [500, "text/plain", str(e).encode("utf-8", "ignore"), {}]
