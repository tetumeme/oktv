# -*- coding: utf-8 -*-
# SexKBJ sexkbj.com 自建源 v1
# WordPress + Retrotube：列表 article.loop-video，封面懒加载 data-src；
# 详情页只有一条 streamtape iframe；直链取播放页里 ('...get_video?...') 括号内串的
# get_video 之后部分拼 https://streamtape.com/ 即可，域名混淆字符全在前半段。

import re
from urllib.parse import quote
from urllib.request import Request, urlopen

HOST = "https://sexkbj.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")

DEF_CATS = [
    {"type_id": "latest", "type_name": "最新"},
    {"type_id": "korean-bj", "type_name": "韩国BJ"},
    {"type_id": "premium", "type_name": "高级"},
    {"type_id": "korean-amateur", "type_name": "素人"},
    {"type_id": "afreecatv", "type_name": "AfreecaTV"},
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

    def init(self, extend=""):
        self.host = HOST

    def _get(self, url, ref=None):
        if not url.startswith("http"):
            url = self.host + url
        hd = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        if ref:
            hd["Referer"] = ref
        try:
            with urlopen(Request(url, headers=hd), timeout=25) as r:
                return r.read().decode("utf-8", "ignore")
        except Exception:
            return ""

    def _clean(self, s):
        s = re.sub(r"<[^>]+>", "", s or "")
        for a, b in (("&amp;", "&"), ("&quot;", '"'), ("&#039;", "'"),
                     ("&#8217;", "'"), ("&ndash;", "-"), ("&nbsp;", " ")):
            s = s.replace(a, b)
        s = re.sub(r"\s+", " ", s).strip()
        s = re.sub(r"_sexkbj$", "", s)
        return s.replace("$", "").replace("#", "").strip()

    def _list(self, h):
        i = h.find("<main")
        j = h.find("</main>")
        if i >= 0 and j > i:
            h = h[i:j]
        items = []
        seen = set()
        for blk in re.findall(r"<article[\s\S]*?</article>", h):
            if "loop-video" not in blk:
                continue
            link = re.search(r'href="(https?://[^"]+)"', blk)
            if not link:
                continue
            url = link.group(1)
            if url in seen:
                continue
            seen.add(url)
            pic = (re.search(r'data-src="([^"]+)"', blk)
                   or re.search(r'<img[^>]+src="([^"]+)"', blk))
            nm = (re.search(r"entry-header[^>]*>[\s\S]*?<span>([\s\S]*?)</span>", blk)
                  or re.search(r'alt="([^"]*)"', blk))
            dur = re.search(r'duration"><i[^>]*></i>\s*([\d:]+)', blk)
            items.append({
                "vod_id": url,
                "vod_name": self._clean(nm.group(1)) if nm else url,
                "vod_pic": pic.group(1) if pic else "",
                "vod_remarks": dur.group(1) if dur else "",
            })
        return items

    def _cat_url(self, tid, pg):
        pg = int(pg or 1)
        if tid == "latest":
            return self.host + ("/" if pg <= 1 else "/page/%d/" % pg)
        base = self.host + "/category/%s/" % tid
        return base if pg <= 1 else base + "page/%d/" % pg

    def homeContent(self, filter=None):
        return {"class": DEF_CATS, "filters": {}}

    def homeVideoContent(self):
        return {"list": self._list(self._get("/"))}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        pg = int(pg or 1)
        h = self._get(self._cat_url(tid, pg))
        items = self._list(h)
        more = 'rel="next"' in h
        return {
            "list": items,
            "page": pg,
            "pagecount": 999 if more else pg,
            "limit": len(items) or 30,
        }

    def searchContent(self, key, quick=False, pg="1"):
        h = self._get(self.host + "/?s=" + quote(key))
        items = self._list(h)
        return {"list": items, "page": 1, "pagecount": 1, "limit": len(items) or 30}

    def detailContent(self, ids):
        url = ids[0]
        h = self._get(url)
        name = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", h)
        pic = re.search(r'og:image" content="([^"]+)"', h)
        dur = re.search(r'duration"><i[^>]*></i>\s*([\d:]+)', h)
        acts = re.findall(r'/actor/[^"]*"[^>]*title="([^"]+)"', h)
        tags = re.findall(r'/tag/[^"]*"[^>]*title="([^"]+)"', h)
        ifr = re.search("(?i)<iframe[^>]+src=" + chr(34) + "([^" + chr(34) + "]+)" + chr(34), h)
        nm = self._clean(name.group(1)) if name else url
        info = []
        if dur:
            info.append("时长 " + dur.group(1))
        if acts:
            info.append("演员 " + " / ".join(acts[:4]))
        if tags:
            info.append("标签 " + " / ".join(tags[:6]))
        play = (nm + "$" + ifr.group(1)) if ifr else ""
        return {"list": [{
            "vod_id": url,
            "vod_name": nm,
            "vod_pic": pic.group(1) if pic else "",
            "vod_remarks": dur.group(1) if dur else "",
            "vod_content": " · ".join(info),
            "vod_play_from": "Streamtape",
            "vod_play_url": play,
        }]}

    def playerContent(self, flag, pid, vipFlags=None):
        u = pid or ""
        if "/embed/" in u:
            return {"parse": 1, "url": u, "jx": 0,
                    "header": {"User-Agent": UA, "Referer": self.host + "/"}}
        if "streamtape.com/e/" in u:
            page = self._get(u, ref="https://streamtape.com/")
            m = re.search(r"\((['\"])([^'\"]*get_video[^'\"]*)\1\)", page)
            if m:
                tail = re.sub(r"^.*?get_video", "get_video", m.group(2))
                tail = tail.replace("&amp;", "&")
                if "token=" in tail:
                    return {
                        "parse": 0,
                        "playUrl": "",
                        "url": "https://streamtape.com/" + tail,
                        "header": {"User-Agent": UA, "Referer": "https://streamtape.com/"},
                    }
            return {"parse": 1, "url": u, "jx": 0}
        return {
            "parse": 0,
            "playUrl": "",
            "url": u,
            "header": {"User-Agent": UA, "Referer": self.host + "/"},
        }

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass
