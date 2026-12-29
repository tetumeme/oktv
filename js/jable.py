# -*- coding: utf-8 -*-
"""Jable（jable01.net）自建源 — 纯标准库。

站点原域名 jable.tv 挂 Cloudflare 挑战、直连抓不动；
jable.sbs -> jable.my -> jable01.net 这条跳转链的终点 jable01.net 不需要 CF，直接抓。
列表：/{tid}/ 翻页 /{tid}/{page}/；搜索 /search/{kw}/?page=N；
详情：/videos/{id}/，播放地址在页面内嵌 `var hlsUrl = '...'`，
      m3u8 与分片都要带 Referer: https://jable01.net/（否则只返回 tip.ts）。
"""

import html as html_lib
import json
import re
import ssl
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

HOST = "https://jable01.net"
# 这个站爱换域名：从跳转入口自动跟随到当前域名（jable.sbs -> jable.my -> jable01.net）
ENTRY = ["https://jable.sbs/latest-updates/",
         "https://jable.my/latest-updates/",
         "https://jable01.net/latest-updates/"]
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")

CATS = [
    {"type_id": "latest-updates", "type_name": "最近更新"},
    {"type_id": "hot", "type_name": "热门影片"},
    {"type_id": "new-release", "type_name": "全新上市"},
    {"type_id": "categories/chinese-subtitle", "type_name": "中文字幕"},
    {"type_id": "categories/uncensored", "type_name": "无码解放"},
    {"type_id": "categories/bdsm", "type_name": "主奴调教"},
    {"type_id": "categories/sex-only", "type_name": "直接开啪"},
    {"type_id": "categories/insult", "type_name": "凌辱快感"},
    {"type_id": "categories/uniform", "type_name": "制服诱惑"},
    {"type_id": "categories/roleplay", "type_name": "角色剧情"},
    {"type_id": "categories/private-cam", "type_name": "盗摄偷拍"},
    {"type_id": "categories/pov", "type_name": "男友视角"},
    {"type_id": "categories/groupsex", "type_name": "多P群交"},
    {"type_id": "categories/pantyhose", "type_name": "丝袜美腿"},
    {"type_id": "categories/lesbian", "type_name": "女同欢愉"},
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
        self._dur = {}
        self._host_cache = ""

    def init(self, extend=""):
        self._dur = {}
        self._host_cache = ""

    def _ssl(self):
        if self._ctx is None:
            try:
                c = ssl.create_default_context()
                c.check_hostname = False
                c.verify_mode = ssl.CERT_NONE
                self._ctx = c
            except Exception:
                self._ctx = False
        return self._ctx

    def _host(self):
        """跟随跳转入口拿到当前可用域名，缓存；全失败退回默认 jable01.net。"""
        if self._host_cache:
            return self._host_cache
        ctx = self._ssl()
        for e in ENTRY:
            try:
                req = Request(e, headers={"User-Agent": UA})
                r = urlopen(req, timeout=20, context=ctx) if ctx else urlopen(req, timeout=20)
                final = r.geturl() or ""
                try:
                    r.close()
                except Exception:
                    pass
                u = urlsplit(final)
                if u.scheme in ("http", "https") and u.netloc:
                    self._host_cache = u.scheme + "://" + u.netloc
                    return self._host_cache
            except Exception:
                continue
        self._host_cache = HOST
        return self._host_cache

    def _get(self, url, referer=None, timeout=25):
        hd = {"User-Agent": UA,
              "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
              "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
        if referer:
            hd["Referer"] = referer
        try:
            req = Request(url, headers=hd)
            ctx = self._ssl()
            if ctx:
                r = urlopen(req, timeout=timeout, context=ctx)
            else:
                r = urlopen(req, timeout=timeout)
            b = r.read()
            try:
                r.close()
            except Exception:
                pass
            return b.decode("utf-8", "ignore")
        except Exception:
            return ""

    @staticmethod
    def _clean(t):
        t = html_lib.unescape(str(t or ""))
        t = re.sub(r"<[^>]+>", " ", t)
        return " ".join(t.split())

    @staticmethod
    def _hq(pic):
        """列表小图 /320x180/1.jpg 换成详情同款高清 preview.jpg（800x536）。"""
        u = str(pic or "")
        if "/320x180/" in u:
            return re.sub(r"/\d+x\d+/[^/]+$", "/preview.jpg", u)
        return u

    def _cards(self, h):
        out = []
        seen = set()
        for m in re.finditer(r'<div[^>]*class="[^"]*video-img-box[^"]*"', h or ""):
            seg = h[m.start():m.start() + 2600]
            lm = re.search(r'href="(?:https?://[^"/]+)?/videos/([a-z0-9-]+)/"', seg)
            if not lm:
                continue
            vid = lm.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            tm = re.search(r'<h6[^>]*class="[^"]*title[^"]*"[^>]*>\s*<a[^>]*>([\s\S]{0,300}?)</a>', seg)
            name = self._clean(tm.group(1)) if tm else ""
            if not name:
                im0 = re.search(r'<img[^>]+alt="([^"]+)"', seg)
                name = self._clean(im0.group(1)) if im0 else vid
            im = re.search(r'data-src="([^"]+)"', seg) or re.search(r'<img[^>]+src="([^"]+)"', seg)
            pic = self._hq(im.group(1)) if im else ""
            dm = re.search(r'<span class="label">([^<]{1,20})</span>', seg)
            dur = self._clean(dm.group(1)) if dm else ""
            bm = re.search(r'<div class="ribbon-top-left">\s*([^<]+?)\s*</div>', seg)
            badge = self._clean(bm.group(1)) if bm else ""
            remark = " · ".join([x for x in (badge, dur) if x])
            if vid and dur:
                self._dur[vid] = dur
            out.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": remark,
            })
        return out

    def _pagecount(self, h, tid):
        p = re.escape(tid.rstrip("/"))
        nums = re.findall(r'/%s/(\d+)/' % p, h or "")
        nums = [int(x) for x in nums if str(x).isdigit()]
        return max(nums) if nums else 1

    def homeContent(self, filter=None):
        h = self._get(self._host() + "/latest-updates/")
        return {"class": list(CATS), "filters": {}, "list": self._cards(h)}

    def homeVideoContent(self):
        h = self._get(self._host() + "/latest-updates/")
        return {"list": self._cards(h)}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        tid = str(tid or "latest-updates").strip("/")
        page = int(pg) if str(pg).isdigit() else 1
        url = self._host() + "/" + tid + "/" + ("%d/" % page if page > 1 else "")
        h = self._get(url, referer=self._host() + "/")
        cards = self._cards(h)
        pc = self._pagecount(h, tid) if h else 1
        return {"list": cards, "page": page,
                "pagecount": max(pc, page if cards else 1),
                "limit": len(cards), "total": 999999}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        page = int(pg) if str(pg).isdigit() else 1
        url = self._host() + "/search/" + quote(kw) + "/" + ("?page=%d" % page if page > 1 else "")
        h = self._get(url, referer=self._host() + "/")
        cards = self._cards(h)
        return {"list": cards, "page": page, "pagecount": 999,
                "limit": len(cards), "total": len(cards)}

    def detailContent(self, ids):
        vid = str(ids[0] if ids else "").strip()
        if not vid:
            return {"list": []}
        h = self._get(self._host() + "/videos/" + vid + "/", referer=self._host() + "/")
        if not h:
            return {"list": []}
        tm = re.search(r'<h4[^>]*>([\s\S]{0,400}?)</h4>', h)
        title = self._clean(tm.group(1)) if tm else vid
        actors = []
        mm = re.search(r'<div class="models">([\s\S]{0,4000}?)</div>', h)
        if mm:
            actors = [self._clean(x) for x in re.findall(r'title="([^"]+)"', mm.group(1)) if x.strip()]
        dm = re.search(r'上市于\s*(\d{4}-\d{2}-\d{2})', h)
        date = dm.group(1) if dm else ""
        km = re.search(r'<meta name="keywords" content="([^"]*)"', h)
        tags = [t.strip() for t in re.split(r'[,，]', km.group(1) if km else "") if t.strip()]
        pm = re.search(r'<video[^>]+poster="([^"]+)"', h)
        poster = html_lib.unescape(pm.group(1)) if pm else ""
        hm = re.search(r"var hlsUrl = '([^']+)'", h)
        hls = html_lib.unescape(hm.group(1)) if hm else ""
        dur = self._dur.get(vid, "")
        remarks = " · ".join([x for x in (dur, "高清原片") if x])
        return {"list": [{
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": self._hq(poster) if poster else "",
            "vod_remarks": remarks,
            "type_name": "、".join(tags[:3]),
            "vod_year": date[:4],
            "vod_area": "日本",
            "vod_actor": " / ".join(actors),
            "vod_director": "",
            "vod_content": "",
            "vod_play_from": "在线播放",
            "vod_play_url": ("正片$" + hls) if hls else "",
        }]}

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "")
        if "$" in u:
            u = u.split("$")[-1]
        if not u:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": ""}
        return {"parse": 0, "jx": 0, "playUrl": "", "url": u,
                "header": {"User-Agent": UA, "Referer": self._host() + "/"}}

    def isVideoFormat(self, url):
        return ".m3u8" in str(url or "").lower()

    def manualVideoCheck(self):
        return False

    def proxy(self, param):
        return None

    def localProxy(self, param):
        return None

    def getDependence(self):
        return []

    def destroy(self):
        pass
