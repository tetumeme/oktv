# -*- coding: utf-8 -*-
"""51短剧（blue.xdrgcewe.cc）Python 点播源 — 自建维护版。
2026-12 站点改版：播放地址不再写进 HTML（服务端已移除 data-play-src，JS 改为请求 API）。
新版链路（2026-12-12 实测）：
  详情 /video/{id}/ ：h1 标题、og:description 简介、封面 /share/video/{id}/cover
  集数/简介：页面内嵌 JSON 的 "episode":"更新至10集" 与 "desc":"…完整简介…"；og:description 只有 70 字、还带「全N集，X月X日更新。」前缀，是残缺版
  播放：GET /api/videos/{id}/play?ep={n}&page_texts=0  ->  data.video_url
        返回 hls.ohjzmm.cn 的 m3u8（带 auth_key；分片 AES-128，key 在 mts.hhjd.mobi）
        playerContent 每次现取，避免 auth_key 过期。
分类 /ai-duanju/ /ai-manju/ /ai-huanlian/ /ai-mogai/，分页 /{page}/，搜索 /search/video/{kw}/
卡片 <div class="hg-drama-card">，封面统一走 /share/video/{id}/cover
"""

import html as html_lib
import json
import re
import ssl
from urllib.parse import quote

HOST = "https://blue.xdrgcewe.cc"
UA = ("Mozilla/5.0 (Linux; Android 16; PKM110 Build/BP2A.250605.015) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.7204.179 "
      "Mobile Safari/537.36")

CATEGORIES = [
    {"type_id": "ai-duanju", "type_name": "AI成人短剧"},
    {"type_id": "ai-manju", "type_name": "AI成人漫剧"},
    {"type_id": "ai-huanlian", "type_name": "AI换脸"},
    {"type_id": "ai-mogai", "type_name": "AI魔改"},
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
        self.host = HOST
        self._ctx = None

    def getName(self):
        return "51短剧"

    def init(self, extend=""):
        self.host = HOST
        if isinstance(extend, str) and extend.strip().startswith("http"):
            self.host = extend.strip().rstrip("/")
        self._ctx = None

    def _ctx_obj(self):
        if self._ctx is not None:
            return self._ctx
        c = None
        try:
            c = ssl.create_default_context()
            c.check_hostname = False
            c.verify_mode = ssl.CERT_NONE
        except Exception:
            c = None
        self._ctx = c
        return c

    def _get(self, path):
        import urllib.request
        url = path if path.startswith("http") else self.host + path
        hd = {"User-Agent": UA,
              "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
              "Accept-Language": "zh-CN,zh;q=0.9",
              "Referer": self.host + "/"}
        try:
            req = urllib.request.Request(url, headers=hd)
            ctx = self._ctx_obj()
            if ctx is not None:
                resp = urllib.request.urlopen(req, timeout=20, context=ctx)
            else:
                resp = urllib.request.urlopen(req, timeout=20)
            data = resp.read()
            try:
                resp.close()
            except Exception:
                pass
            return data.decode("utf-8", "ignore")
        except Exception:
            return ""

    def _abs(self, u):
        u = str(u or "").strip()
        if not u:
            return ""
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("/"):
            return self.host + u
        return u

    @staticmethod
    def _clean(t):
        t = re.sub(r"<[^>]+>", "", str(t or ""))
        t = html_lib.unescape(t)
        return re.sub(r"\s+", " ", t).strip()

    def _cards(self, h):
        out = []
        seen = set()
        for blk in re.split(r'<div class="hg-drama-card"', h or "")[1:]:
            m = re.search(r'href="/video/(\d+)/"', blk)
            if not m:
                continue
            vid = m.group(1)
            if vid in seen:
                continue
            t = re.search(r'<img[^>]+alt="([^"]*)"', blk)
            name = self._clean(t.group(1)) if t else ""
            if not name:
                t2 = re.search(r'__title">\s*<a[^>]*>([\s\S]*?)</a>', blk)
                name = self._clean(t2.group(1)) if t2 else ""
            if not name:
                continue
            p = re.search(r'data-src="([^"]+)"', blk)
            if not p:
                p = re.search(r'<img[^>]+src="([^"]+)"', blk)
            e = re.search(r'__episode">([^<]*)<', blk)
            tg = re.findall(r'class="hg-tag"[^>]*>([^<]{1,20})<', blk)
            seen.add(vid)
            out.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": HOST + "/share/video/" + vid + "/cover",
                "vod_remarks": self._clean(e.group(1)) if e else "",
                "type_name": " · ".join(tg[:2]),
            })
        return out

    def homeContent(self, filter=None):
        return {"class": list(CATEGORIES), "filters": {},
                "list": self._cards(self._get("/"))}

    def homeVideoContent(self):
        return {"list": self._cards(self._get("/"))}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        page = int(pg) if str(pg).isdigit() else 1
        path = "/%s/" % tid
        if page > 1:
            path += "%d/" % page
        cards = self._cards(self._get(path))
        return {"list": cards, "page": page, "pagecount": 999,
                "limit": len(cards), "total": len(cards)}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        cards = self._cards(self._get("/search/video/%s/" % quote(kw)))
        return {"list": cards, "page": 1, "pagecount": 1,
                "limit": len(cards), "total": len(cards)}

    def _play_url(self, vid, ep):
        t = self._get("/api/videos/%s/play?ep=%d&page_texts=0" % (vid, ep))
        if not t:
            return ""
        try:
            o = json.loads(t)
        except Exception:
            return ""
        d = o.get("data") if isinstance(o.get("data"), dict) else {}
        return str(d.get("video_url") or "")

    def detailContent(self, ids):
        vid = str(ids[0]) if ids else ""
        if not vid:
            return {"list": []}
        h = self._get("/video/%s/" % vid)
        diag = "空页"
        if h:
            diag = "无线路 h=%d" % len(h)
        m = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", h or "")
        name = self._clean(m.group(1)) if m else vid
        pic = HOST + "/share/video/" + vid + "/cover"
        desc = ""
        h2 = html_lib.unescape(h or "")
        for dm in re.finditer(r'"desc"\s*:\s*"([^"]{4,3000})"', h2):
            tail = h2[dm.end():dm.end() + 700]
            if ('"id"' in tail) and (('"%s"' % vid) in tail):
                desc = dm.group(1).strip()
                break
        if not desc:
            dm = re.search(r'"desc"\s*:\s*"([^"]{4,3000})"', h2)
            if dm:
                desc = dm.group(1).strip()
        if not desc:
            dm = re.search(r'property="og:description" content="([^"]*)"', h or "")
            if not dm:
                dm = re.search(r'name="description" content="([^"]*)"', h or "")
            if dm:
                desc = self._clean(dm.group(1))
                desc = re.sub(r"^.*?全\s*\d+\s*集[，,][^。]{0,20}。", "", desc).strip()
                desc = re.sub(r"[….、，\s]*免费在线观看[\s\S]*$", "", desc).strip()
        total = 0
        for pat in (r'&#34;episode&#34;\s*:\s*&#34;[^&]{0,14}?(\d+)\s*集',
                    r'全\s*(\d+)\s*集',
                    r'更新至\s*(\d+)\s*集'):
            em = re.search(pat, h or "")
            if em:
                try:
                    total = int(em.group(1))
                except Exception:
                    total = 0
                if total > 0:
                    break
        if total <= 0:
            total = 1
        if total > 300:
            total = 300
        eps = [("第%d集" % i, "dj51:%s:%d" % (vid, i)) for i in range(1, total + 1)]
        genre = []
        gm = re.search(r'"genre"\s*:\s*\[([^\]]{0,300})\]', h or "")
        if gm:
            for gg in re.findall(r'"([^"]{1,20})"', gm.group(1)):
                if gg not in genre:
                    genre.append(gg)
        type_name = " · ".join(genre[:3])
        year = ""
        ym = re.search(r'"datePublished"\s*:\s*"(\d{4})', h or "")
        if ym:
            year = ym.group(1)
        dur = ""
        dm2 = re.search(r'"duration"\s*:\s*"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?"', h or "")
        if dm2:
            hh2 = int(dm2.group(1) or 0)
            mm2 = int(dm2.group(2) or 0)
            ss2 = int(dm2.group(3) or 0)
            if hh2:
                dur = "%d:%02d:%02d" % (hh2, mm2, ss2)
            elif mm2 or ss2:
                dur = "%d:%02d" % (mm2, ss2)
        remark = " · ".join([x for x in (dur, type_name) if x]) or (("共%d集" % len(eps)) if len(eps) > 1 else diag)
        return {"list": [{
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic,
            "type_name": type_name,
            "vod_year": year,
            "vod_remarks": remark,
            "vod_content": desc,
            "vod_play_from": "51短剧",
            "vod_play_url": "#".join(["%s$%s" % (lb, u) for lb, u in eps]),
        }]}

    def playerContent(self, flag, id, vipFlags=None):
        u = html_lib.unescape(str(id or ""))
        if "$" in u:
            u = u.split("$")[-1]
        m = re.match(r"^dj51:(\d+):(\d+)$", u)
        if m:
            url = self._play_url(m.group(1), int(m.group(2)))
            if url:
                return {"parse": 0, "jx": 0, "playUrl": "", "url": url,
                        "header": {"User-Agent": UA, "Referer": self.host + "/"}}
            return {"parse": 0, "jx": 0, "playUrl": "", "msg": "取播放地址失败"}
        if u.startswith("http"):
            return {"parse": 0, "jx": 0, "playUrl": "", "url": u,
                    "header": {"User-Agent": UA, "Referer": self.host + "/"}}
        return {"parse": 1, "jx": 0, "playUrl": "", "url": u,
                "header": {"Referer": self.host + "/"}}

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return ".m3u8" in u or ".mp4" in u or ".ts" in u

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    def getDependence(self):
        return []

    def destroy(self):
        pass
