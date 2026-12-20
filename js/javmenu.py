# -*- coding: utf-8 -*-
# JAVMenu（javmenu.com）自建源 v1
# 列表：.card.my-1（首个为广告卡，无 /zh/{code} 链接自动跳过）
# 详情：h1 内「番号 + 标题」；影片资料块：番号 / 发佈于 / 时长 / 导演 / 系列 / 类别 / 女优
# 播放：详情页 data-m3u8（线路 1/2…），直连 m3u8（CDN 不校验 Referer）
# 搜索：/zh/search/{kw}?page=N

import html as html_lib
import json
import re
import ssl
from urllib.parse import quote
from urllib.request import Request, urlopen

HOST = "https://javmenu.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")

CATS = [
    {"type_id": "censored", "type_name": "有码"},
    {"type_id": "uncensored", "type_name": "无码"},
    {"type_id": "western", "type_name": "欧美"},
    {"type_id": "fc2", "type_name": "FC2"},
    {"type_id": "hanime", "type_name": "成人动画"},
    {"type_id": "chinese", "type_name": "国产"},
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
        return "JAVMenu"

    def init(self, extend=""):
        self.host = HOST
        self._ctx = None
        if isinstance(extend, str) and extend.strip():
            try:
                cfg = json.loads(extend)
                if isinstance(cfg, dict) and cfg.get("host"):
                    self.host = str(cfg.get("host")).rstrip("/")
            except Exception:
                pass

    def _ssl_ctx(self):
        if self._ctx is None:
            try:
                c = ssl.create_default_context()
                c.check_hostname = False
                c.verify_mode = ssl.CERT_NONE
                self._ctx = c
            except Exception:
                self._ctx = None
        return self._ctx

    def _get(self, path, timeout=15):
        url = path if path.startswith("http") else self.host + path
        hd = {"User-Agent": UA,
              "Accept": "text/html,application/xhtml+xml,application/json,*/*;q=0.8",
              "Accept-Language": "zh-CN,zh;q=0.9"}
        try:
            req = Request(url, headers=hd)
            ctx = self._ssl_ctx()
            resp = urlopen(req, timeout=timeout, context=ctx) if ctx else urlopen(req, timeout=timeout)
            body = resp.read()
            try:
                resp.close()
            except Exception:
                pass
            return body.decode("utf-8", "ignore")
        except Exception:
            return ""

    def _clean(self, t):
        t = re.sub(r"<[^>]+>", " ", str(t or ""))
        t = html_lib.unescape(t.replace("&nbsp;", " "))
        return re.sub(r"\s+", " ", t).strip()

    def _cards(self, h):
        out = []
        seen = set()
        for p in re.split(r'class="card my-1[^"]*"', str(h or ""))[1:]:
            p = p[:3000]
            m = re.search(r'/zh/([A-Za-z0-9_-]{2,60})"', p)
            if not m:
                continue
            code = m.group(1)
            if code in seen:
                continue
            tm = re.search(r'class="card-title[^"]*"[^>]*>([\s\S]{1,400}?)</h5>', p)
            cname = self._clean(tm.group(1)) if tm else ""
            if not cname:
                continue
            name = cname
            pm = re.search(r'<p[^>]*title="([^"]*)"', p)
            if pm:
                ttl = self._clean(pm.group(1))
                if ttl:
                    name = (cname + " " + ttl).strip()
            img = ""
            im = re.search(r'data-src="([^"]+)"', p)
            if not im:
                im = re.search(r'<img[^>]+src="([^"]+)"', p)
            if im:
                img = im.group(1)
            year = ""
            ym = re.search(r'<time[^>]*datetime="(\d{4})', p)
            if ym:
                year = ym.group(1)
            marks = []
            bi = p.find('class="video-card__badges')
            if bi >= 0:
                be = p.find('</div>', bi)
                bseg = p[bi:be if be > 0 else bi + 600]
                for sp in bseg.split('<span')[1:]:
                    if '>' not in sp or '</span>' not in sp:
                        continue
                    bv = self._clean(sp.split('>', 1)[1].split('</span>', 1)[0])
                    if bv and bv not in marks:
                        marks.append(bv)
            seen.add(code)
            out.append({"vod_id": code, "vod_name": name, "vod_pic": img,
                        "vod_remarks": " · ".join(marks), "vod_year": year})
        return out

    def _pagecount(self, h):
        mx = 1
        for m in re.finditer(r"[?&]page=(\d+)", str(h or "")):
            try:
                v = int(m.group(1))
                if v > mx:
                    mx = v
            except Exception:
                pass
        return mx

    def homeContent(self, filter=None):
        h = self._get("/zh/censored")
        return {"class": list(CATS), "filters": {}, "list": self._cards(h)}

    def homeVideoContent(self):
        return {"list": self._cards(self._get("/zh/censored"))}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        t = str(tid or "").strip() or "censored"
        try:
            p = int(pg)
        except Exception:
            p = 1
        url = "/zh/" + quote(t)
        if p > 1:
            url += "?page=%d" % p
        h = self._get(url)
        lst = self._cards(h)
        return {"list": lst, "page": p, "pagecount": self._pagecount(h),
                "limit": len(lst), "total": 0}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        try:
            p = int(pg)
        except Exception:
            p = 1
        url = "/zh/search/" + quote(kw)
        if p > 1:
            url += "?page=%d" % p
        h = self._get(url)
        lst = self._cards(h)
        return {"list": lst, "page": p, "pagecount": self._pagecount(h),
                "limit": len(lst), "total": 0}

    def detailContent(self, ids):
        vid = str(ids[0]) if ids else ""
        if not vid:
            return {"list": []}
        h = self._get("/zh/" + quote(vid))
        if not h:
            return {"list": [], "msg": "详情页获取失败：" + vid}
        hz = re.sub(r"\s+", " ", h)

        title = ""
        m = re.search(r"<h1[^>]*>([\s\S]{0,800}?)</h1>", hz)
        if m:
            title = self._clean(m.group(1))
        title = re.sub(r"\s*(免费AV在线看|免费在线观看|在线看)\s*$", "", title).strip()
        if not title:
            m = re.search(r'property="og:title" content="([^"]+)"', hz)
            title = self._clean(m.group(1)) if m else vid

        pic = ""
        m = re.search(r'property="og:image" content="([^"]+)"', hz)
        if m:
            pic = html_lib.unescape(m.group(1))

        date = ""
        m = re.search(r"发佈于:&nbsp;</span> <span>([^<]+)</span>", hz)
        if m:
            date = m.group(1).strip()
        dur = ""
        m = re.search(r"时长:&nbsp;</span> <span>([^<]+)</span>", hz)
        if m:
            dur = self._clean(m.group(1))
        director = ""
        m = re.search(r"导演:&nbsp;</span> <a[^>]*>([\s\S]{0,200}?)</a>", hz)
        if m:
            director = self._clean(m.group(1))
        series = ""
        m = re.search(r"系列:&nbsp;</span> <a[^>]*>([\s\S]{0,200}?)</a>", hz)
        if m:
            series = self._clean(m.group(1))

        genres = []
        m = re.search(r"类别:&nbsp;</span> <div>([\s\S]{0,1200}?)</div>", hz)
        if m:
            for g in re.findall(r"<a[^>]*>[^<]{0,40}</a>", m.group(1)):
                gv = self._clean(g)
                if gv and gv not in genres:
                    genres.append(gv)

        acts = []
        m = re.search(r"女优:&nbsp;</span> <div>([\s\S]{0,1500}?)</div>", hz)
        if m:
            for g in re.findall(r"<a[^>]*>[^<]{0,40}</a>", m.group(1)):
                av = self._clean(g)
                if av and av not in acts:
                    acts.append(av)

        urls = []
        for mm in re.finditer(r'data-m3u8="([^"]+)"', h or ""):
            u = html_lib.unescape(mm.group(1)).strip()
            if u.startswith("http") and u not in urls:
                urls.append(u)

        year = date[:4] if len(date) >= 4 else ""
        cat_txt = " · ".join(genres)
        remark = " · ".join([x for x in (dur, cat_txt) if x])
        tname = series or (genres[0] if genres else "")
        actor = " / ".join(acts)

        froms = []
        groups = []
        if urls:
            eps = []
            for i, u in enumerate(urls):
                froms.append("在线播放%d" % (i + 1))
                eps.append("播放$" + u)
            groups.append("#".join(eps))
        magnets = self._magnets(h)
        if magnets:
            meps = []
            for i, ms in enumerate(magnets):
                nm = ms[0] or ""
                nm = ("磁力%d %s" % (i + 1, nm)) if nm else ("磁力%d" % (i + 1))
                nm = nm.replace("$", " ").replace("#", " ").strip()
                meps.append(nm + "$" + ms[1].replace("$", "%24").replace("#", "%23"))
            froms.append("磁力播放")
            groups.append("#".join(meps))
        if froms:
            play_from = "$$$".join(froms)
            play_url = "$$$".join(groups)
        else:
            play_from = "JAVMenu"
            play_url = ""
            remark = "无在线看"

        return {"list": [{
            "vod_id": vid,
            "vod_name": title or vid,
            "vod_pic": pic,
            "vod_remarks": remark,
            "type_name": tname,
            "vod_year": year,
            "vod_content": "",
            "vod_actor": actor,
            "vod_director": director,
            "vod_play_from": play_from,
            "vod_play_url": play_url,
        }]}

    def _magnets(self, h):
        out = []
        seen = set()
        s = str(h or "")
        i = s.find('id="content1"')
        if i >= 0:
            s = s[i:i + 12000]
        for m in re.finditer(r"<tr[^>]*>([\s\S]{0,1500}?)</tr>", s):
            row = m.group(1)
            hm = re.search(r'href="(magnet:[^"]+)"', row)
            if not hm:
                continue
            u = html_lib.unescape(hm.group(1)).strip()
            if not u.startswith("magnet:") or u in seen:
                continue
            seen.add(u)
            badges = []
            for b in re.findall(r"badge[^>]*>([^<]{1,20})</span>", row):
                bv = self._clean(b)
                if bv and bv not in badges:
                    badges.append(bv)
            out.append((" · ".join(badges), u))
        return out

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "")
        if "$" in u:
            u = u.split("$")[-1]
        header = {"User-Agent": UA, "Referer": self.host + "/"}
        if u.startswith("http"):
            return {"parse": 0, "jx": 0, "playUrl": "", "url": u, "header": header}
        return {"parse": 1, "jx": 0, "playUrl": "", "url": u, "header": header}

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return ".m3u8" in u or ".mp4" in u
