# -*- coding: utf-8 -*-
"""麻豆视频 自建源 v1 — 地址由发布页 7000.me 动态解析（纯标准库）。

- 地址：先读发布页 https://www.7000.me/（备用 http://www.x95.cc/），取“麻豆传媒”那一行
  链接的域名并强制 https；发布页读不到才回退 https://18md.me。
- MacCMS(stui) 站：
  列表 /index.php/vod/show/id/{tid}/page/{p}.html
  卡片 a.stui-vodlist__thumb 的 href=/index.php/vod/play/id/{id}/sid/{s}/nid/{n}.html
       title=标题、data-original=封面
  搜索 /index.php/vod/search.html?wd=kw，翻页 /index.php/vod/search/page/{p}/wd/{kw}.html
  详情 /index.php/vod/detail/id/{id}.html（h1.title、p.data、#desc 简介、播放列表 ul）
  播放 播放页 var player_aaaa={...} 的 url；部分 url 少了 .m3u8（/index 404 → 加 .m3u8 才 200）
  m3u8 单档直连 200、不校验 Referer；封面图床直连可加载。
"""

import html as html_lib
import json
import re
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def __init__(self):
            pass

UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/128.0.0.0 Mobile Safari/537.36")
LANDING = ("https://www.7000.me/", "http://www.x95.cc/")
FALLBACK_HOST = "https://18md.me"
TTL = 1800

_CACHE = {"host": "", "h_ts": 0.0, "cats": [], "c_ts": 0.0}


class Spider(BaseSpider):
    def __init__(self):
        try:
            BaseSpider.__init__(self)
        except Exception:
            pass
        self.host = FALLBACK_HOST

    def getName(self):
        return "麻豆视频"

    def init(self, extend=""):
        pass

    @staticmethod
    def _clean(t):
        t = html_lib.unescape(str(t or ""))
        t = re.sub(r"<[^>]+>", " ", t)
        return " ".join(t.split())

    @staticmethod
    def _raw(url, referer="", timeout=20):
        hd = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        if referer:
            hd["Referer"] = referer
        try:
            with urlopen(Request(url, headers=hd), timeout=timeout) as r:
                return r.read().decode("utf-8", "ignore")
        except Exception:
            return ""

    def _get(self, url, referer=""):
        if not referer:
            referer = (self.host or FALLBACK_HOST) + "/"
        return self._raw(url, referer)

    # ---------- 发布页 -> 站点域名 ----------

    def _host(self, fresh=False):
        now = time.time()
        c = _CACHE
        if not fresh and c["host"] and now - c["h_ts"] < TTL:
            self.host = c["host"]
            return self.host
        for lp in LANDING:
            h = self._raw(lp)
            if not h:
                continue
            cands = []
            for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>([^<]*)</a>', h):
                href, txt = m.group(1).strip(), m.group(2)
                if "麻豆" not in txt:
                    continue
                cands.append((0 if "传媒" in txt else 1, href))
            cands.sort(key=lambda x: x[0])
            for _, href in cands:
                base = href
                if base.startswith("//"):
                    base = "https:" + base
                if base.startswith("http://"):
                    base = "https://" + base[7:]
                base = base.rstrip("/")
                if not base.startswith("https://"):
                    continue
                page = self._raw(base + "/")
                if page and ("stui-vodlist" in page or "/vod/" in page):
                    c["host"], c["h_ts"] = base, now
                    self.host = base
                    return base
        self.host = c["host"] or FALLBACK_HOST
        return self.host

    # ---------- 分类 ----------

    def _cats(self, host):
        now = time.time()
        c = _CACHE
        if c["cats"] and now - c["c_ts"] < TTL:
            return c["cats"]
        out, seen = [], set()
        h = self._get(host + "/")
        menus = []
        for m in re.finditer(r'href="/index\.php/vod/type/id/(\d+)\.html"[^>]*>([^<]+)<', h):
            tid, nm = m.group(1), self._clean(m.group(2))
            if nm and tid not in seen:
                seen.add(tid)
                menus.append((tid, nm))
        for tid, nm in menus:
            out.append({"type_id": tid, "type_name": nm})
            ph = self._get("%s/index.php/vod/type/id/%s.html" % (host, tid))
            for mm in re.finditer(r'href="/index\.php/vod/show/id/(\d+)\.html"[^>]*>([^<]+)<', ph):
                sid, sn = mm.group(1), self._clean(mm.group(2))
                if sn and sid not in seen:
                    seen.add(sid)
                    out.append({"type_id": sid, "type_name": sn})
        if out:
            c["cats"], c["c_ts"] = out, now
        return out or [{"type_id": "1", "type_name": "麻豆视频"}]

    # ---------- 列表卡片 ----------

    @staticmethod
    def _pagecount(h):
        m = re.search(r'class="num">\s*\d+\s*/\s*(\d+)\s*<', h or "")
        if m:
            try:
                return max(1, int(m.group(1)))
            except Exception:
                pass
        return 1

    def _cards(self, h, host):
        out, seen = [], set()
        h = h or ""
        for m in re.finditer(r'<a[^>]+class="[^"]*stui-vodlist__thumb[^"]*"[^>]*>', h):
            tag = m.group(0)
            hm = re.search(r'href="([^"]+)"', tag)
            if not hm:
                continue
            vm = re.search(r'/vod/play/id/(\d+)', hm.group(1))
            if not vm:
                continue
            vid = vm.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            nm = re.search(r'title="([^"]*)"', tag)
            pm = (re.search(r'data-original="([^"]+)"', tag)
                  or re.search(r'src="(https?://[^"]+)"', tag))
            name = self._clean(nm.group(1)) if nm else vid
            pic = pm.group(1).strip() if pm else ""
            if pic.startswith("//"):
                pic = "https:" + pic
            win = h[m.end():m.end() + 700]
            year, rem = "", ""
            dm = re.search(r'<p class="text[^"]*"[^>]*>([^<]*)</p>', win)
            if dm:
                t = self._clean(dm.group(1))
                ym = re.search(r'(20\d{2})-\d{1,2}-\d{1,2}', t)
                if ym:
                    year = ym.group(1)
                    rem = t[ym.end():].strip(" -")
                elif re.match(r'^\d{1,2}:\d{2}', t):
                    rem = t
            if not rem:
                sp = re.search(r'<span class="pic-text[^"]*"[^>]*>([^<]+)</span>', win)
                if sp:
                    rem = self._clean(sp.group(1))
            out.append({"vod_id": vid, "vod_name": name, "vod_pic": pic,
                        "vod_remarks": rem, "vod_year": year})
        return out

    # ---------- 入口 ----------

    def homeContent(self, filter=None):
        host = self._host()
        return {"class": self._cats(host)}

    def homeVideoContent(self):
        host = self._host()
        return {"list": self._cards(self._get(host + "/"), host)}

    def categoryContent(self, tid, pg="1", filter=None, extend=None):
        host = self._host()
        try:
            p = max(1, int(pg))
        except Exception:
            p = 1
        url = "%s/index.php/vod/show/id/%s/page/%d.html" % (host, tid, p)
        h = self._get(url)
        pc = self._pagecount(h)
        return {"page": p, "pagecount": pc, "limit": 36,
                "total": pc * 36, "list": self._cards(h, host)}

    def searchContent(self, key, quick=False, pg="1"):
        host = self._host()
        try:
            p = max(1, int(pg))
        except Exception:
            p = 1
        kw = quote(str(key or "").strip())
        if p > 1:
            url = "%s/index.php/vod/search/page/%d/wd/%s.html" % (host, p, kw)
        else:
            url = "%s/index.php/vod/search.html?wd=%s" % (host, kw)
        h = self._get(url)
        return {"page": p, "pagecount": self._pagecount(h), "limit": 10,
                "list": self._cards(h, host)}

    def detailContent(self, ids):
        host = self._host()
        out = []
        for raw_id in (ids or []):
            vid = str(raw_id).strip()
            if not vid:
                continue
            h = self._get("%s/index.php/vod/detail/id/%s.html" % (host, vid))
            if not h:
                continue
            tm = re.search(r'<h1 class="title"[^>]*>([^<]+)', h)
            name = self._clean(tm.group(1)) if tm else vid

            def flab(lab):
                mm = re.search(lab + r'：</span>\s*(?:<a[^>]*>)?([^<]*)', h)
                return self._clean(mm.group(1)) if mm else ""

            kind = flab("类型")
            area = flab("地区")
            year = flab("年份")
            actor = flab("主演")
            director = flab("导演")
            upd = flab("更新")
            if (not year) or year == "未知":
                ym = re.search(r'(20\d{2})', upd)
                year = ym.group(1) if ym else ""
            if area == "未知":
                area = ""
            if actor == "未知":
                actor = ""
            if director == "未知":
                director = ""
            dcm = re.search(r'id="desc"[\s\S]*?<p class="col-pd">([\s\S]*?)</p>', h)
            content = self._clean(dcm.group(1)) if dcm else ""
            pm = re.search(r'<img[^>]+class="[^"]*lazyload[^"]*"[^>]+data-original="([^"]+)"', h)
            pic = pm.group(1).strip() if pm else ""
            if pic.startswith("//"):
                pic = "https:" + pic
            eps = []
            ulm = re.search(r'<ul class="stui-content__playlist[^"]*">([\s\S]*?)</ul>', h)
            if ulm:
                for mm in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>([^<]+)</a>', ulm.group(1)):
                    eps.append("%s$%s" % (self._clean(mm.group(2)), mm.group(1)))
            if not eps:
                eps = ["正片$/index.php/vod/play/id/%s/sid/1/nid/1.html" % vid]
            out.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_year": year,
                "vod_area": area,
                "vod_actor": actor,
                "vod_director": director,
                "type_name": kind,
                "vod_remarks": upd,
                "vod_content": content,
                "vod_play_from": "麻豆视频",
                "vod_play_url": "#".join(eps),
            })
        return {"list": out}

    def playerContent(self, flag, id, vipFlags=None):
        host = self._host()
        v = str(id or "").strip()
        if v.startswith("http"):
            purl = v
        elif v.startswith("/"):
            purl = host + v
        else:
            purl = host + "/" + v
        hdr = {"User-Agent": UA, "Referer": host + "/"}
        h = self._get(purl)
        j = None
        i = h.find("player_aaaa")
        if i >= 0:
            s = h.find("{", i)
            e = h.find("</script>", s)
            if s >= 0 and e > s:
                blob = h[s:e].strip().rstrip(";").strip()
                try:
                    j = json.loads(blob)
                except Exception:
                    j = None
        if not isinstance(j, dict):
            return {"parse": 1, "jx": 0, "url": purl, "header": hdr}
        enc = j.get("encrypt")
        u = str(j.get("url") or "").strip()
        if (enc not in (0, "0")) or not u:
            return {"parse": 1, "jx": 0, "url": purl, "header": hdr}
        if u.startswith("//"):
            u = "https:" + u
        if u.startswith("http://"):
            u = "https://" + u[7:]
        if not re.search(r'\.(m3u8|mp4|flv|mkv|ts|m4v)(\?|$)', u, re.I):
            u = u.rstrip("/") + ".m3u8"
        return {"parse": 0, "jx": 0, "playUrl": "", "url": u, "header": hdr}

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass
