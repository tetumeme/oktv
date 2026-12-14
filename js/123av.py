# -*- coding: utf-8 -*-
"""123AV（123av.com）自建源 — 纯标准库。

站点结构（2026-11-14 实测）：
  列表  /cn/{tid}?page=N     卡片 div.card > a.card__cover[href=/cn/v/{id}]
  详情  /cn/v/{id}           播放 iframe 指向 https://sadie-shop.site/e/{code}?poster=...
  真流  GET https://sadie-shop.site/stream?id={code}
        -> {"status":"ok","media":{"stream":"https://.../video.m3u8","vtt":"..."}}

注意：站点把播放地址换成了 sadie-shop.site 的中转页，原 userScript 直接把
      iframe URL 当播放地址，所以一直没有线路；这里改成取 code 再问 stream 接口。
"""

import html as html_lib
import json
import re
import ssl
from urllib.parse import quote
from urllib.request import Request, urlopen

HOST = "https://123av.com"
EMBED = "https://sadie-shop.site"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")

CATS = [
    {"type_id": "new", "type_name": "最近更新"},
    {"type_id": "hot", "type_name": "热门"},
    {"type_id": "recent", "type_name": "最新添加"},
    {"type_id": "censored", "type_name": "有码"},
    {"type_id": "uncensored", "type_name": "无码"},
    {"type_id": "uncensored-leaked", "type_name": "无码泄露"},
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
        return "123AV"

    def init(self, extend=""):
        self.host = HOST
        if isinstance(extend, str) and extend.strip().startswith("http"):
            self.host = extend.strip().rstrip("/")
        elif isinstance(extend, dict):
            h = str(extend.get("host") or "")
            if h.startswith("http"):
                self.host = h.rstrip("/")
        self._ctx = None

    def _ssl_ctx(self):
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

    def _fetch(self, url, referer=None, origin=None):
        hd = {
            "User-Agent": UA,
            "Accept": "text/html,application/json,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        if referer:
            hd["Referer"] = referer
        if origin:
            hd["Origin"] = origin
        try:
            req = Request(url, headers=hd)
            ctx = self._ssl_ctx()
            if ctx is not None:
                resp = urlopen(req, timeout=25, context=ctx)
            else:
                resp = urlopen(req, timeout=25)
            data = resp.read()
            try:
                resp.close()
            except Exception:
                pass
            return data.decode("utf-8", "ignore")
        except Exception:
            return ""

    def _get(self, path):
        url = path if path.startswith("http") else self.host + path
        return self._fetch(url, referer=self.host + "/")

    @staticmethod
    def _clean(t):
        t = re.sub(r"<[^>]+>", "", str(t or ""))
        t = html_lib.unescape(t)
        return re.sub(r"\s+", " ", t).strip()

    @staticmethod
    def _proxy(url):
        from urllib.parse import quote
        return "http://127.0.0.1:9978/proxy?do=py&url=" + quote(url, safe="")

    @staticmethod
    def _hq(u):
        u = str(u or "")
        i = u.find("/img2/s")
        if i < 0:
            return u
        j = u.find("/", i + 8)
        if j < 0:
            return u
        return u[:i] + "/img2/s1080" + u[j:]

    def _cards(self, h):
        out = []
        seen = set()
        for m in re.finditer(r'<div class="card"', h or ""):
            seg = h[m.start():m.start() + 3200]
            hm = re.search(r'class="card__cover"[^>]*href="([^"]+)"', seg)
            if not hm:
                continue
            vm = re.search(r'/v/([^"?#/]+)', hm.group(1))
            if not vm:
                continue
            vid = vm.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            im = re.search(r'class="card__img"[^>]*src="([^"]+)"', seg)
            if not im:
                im = re.search(r'data-preview="([^"]+)"', seg)
            tm = re.search(r'class="card__title"[^>]*>([\s\S]{0,400}?)</', seg)
            dm = re.search(r'class="card__dur">([^<]*)<', seg)
            out.append({
                "vod_id": vid,
                "vod_name": self._clean(tm.group(1)) if tm else vid,
                "vod_pic": self._hq(im.group(1)) if im else "",
                "vod_remarks": self._clean(dm.group(1)) if dm else "",
                "style": {"type": "rect", "ratio": 1.5},
            })
        return out

    def homeContent(self, filter=None):
        return {"class": list(CATS), "filters": {}, "list": self._cards(self._get("/cn/new"))}

    def homeVideoContent(self):
        return {"list": self._cards(self._get("/cn/new"))}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        page = int(pg) if str(pg).isdigit() else 1
        t = str(tid or "new")
        cards = self._cards(self._get("/cn/" + t + "?page=" + str(page)))
        return {"list": cards, "page": page, "pagecount": 999,
                "limit": len(cards), "total": 999999}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        page = int(pg) if str(pg).isdigit() else 1
        cards = self._cards(self._get("/cn/search?keyword=" + quote(kw) + "&page=" + str(page)))
        return {"list": cards, "page": page, "pagecount": 999,
                "limit": len(cards), "total": 999999}

    def _stream(self, code):
        txt = self._fetch(EMBED + "/stream?id=" + code,
                          referer=EMBED + "/e/" + code, origin=EMBED)
        try:
            j = json.loads(txt)
        except Exception:
            return ""
        media = j.get("media") or {}
        return str(media.get("stream") or "")

    @staticmethod
    def _summ(h):
        h = h or ""
        i = h.find("watch__desc-text")
        if i < 0:
            return ""
        gt = h.find(">", i)
        e = h.find("</p>", gt)
        if gt < 0 or e <= gt:
            return ""
        t = h[gt + 1:e]
        t = t.replace("&lt;br /&gt;", chr(10)).replace("&lt;br/&gt;", chr(10)).replace("&lt;br&gt;", chr(10))
        t = t.replace("&amp;", "&").replace("&quot;", chr(34)).replace("&#039;", chr(39)).replace("&nbsp;", " ")
        lines = []
        for one in t.split(chr(10)):
            one = one.strip()
            if one:
                lines.append(one)
        return chr(10).join(lines)

    def detailContent(self, ids):
        vid = str(ids[0]) if ids else ""
        if not vid:
            return {"list": []}
        h = self._get("/cn/v/" + quote(vid))
        title = ""
        m = re.search(r"<h1[^>]*>([\s\S]{0,300}?)</h1>", h)
        if m:
            title = self._clean(m.group(1))
        if not title:
            m = re.search(r'property="og:title" content="([^"]+)"', h)
            title = self._clean(m.group(1)) if m else vid
        title = re.sub(r"\s*—\s*123AV.*$", "", title).strip()
        pic = ""
        m = re.search(r'property="og:image" content="([^"]+)"', h)
        if m:
            pic = m.group(1)
        stream = ""
        resp = ""
        h2 = re.sub(r"\\+/", "/", h)
        codes = re.findall(r"sadie-shop\.site/e/([A-Za-z0-9_]+)", h2)
        for code in codes:
            resp = self._fetch(EMBED + "/stream?id=" + code,
                               referer=EMBED + "/e/" + code, origin=EMBED)
            try:
                j = json.loads(resp)
                stream = str((j.get("media") or {}).get("stream") or "")
            except Exception:
                stream = ""
            if stream:
                break
        info = []
        meta = {}
        summary = self._summ(h)
        for _im in re.finditer(r"<dt>([^<]{1,20})</dt>\s*<dd[^>]*>([\s\S]{0,400}?)</dd>", h):
            _ik = self._clean(_im.group(1))
            _iraw = _im.group(2)
            _chips = re.findall(r"<a[^>]*>([^<]{1,40})</a>", _iraw)
            _iv = " · ".join(self._clean(x) for x in _chips) if _chips else self._clean(_iraw)
            if _ik and _iv:
                info.append("%s：%s" % (_ik, _iv))
                meta[_ik] = _iv
        # 同一番号的其他版本（如「无码泄露」）也挂进选集
        plays = []
        if stream:
            plays.append(("正片", stream))
        vm = re.search(r'<div class="watch__versions">([\s\S]{0,3000}?)</div>', h or "")
        if vm:
            for am in re.finditer(r'href="(/cn/v/[^"]+)"[^>]*>([^<]{1,30})</a>', vm.group(1)):
                vhref = am.group(1)
                vlabel = re.sub(r"[#$]", " ", self._clean(am.group(2))).strip() or "其他版本"
                if not vhref:
                    continue
                ph = self._get(vhref)
                hh = re.sub(r"\\+/", "/", ph or "")
                for cd in re.findall(r"sadie-shop\.site/e/([A-Za-z0-9_]+)", hh):
                    rp = self._fetch(EMBED + "/stream?id=" + cd,
                                     referer=EMBED + "/e/" + cd, origin=EMBED)
                    try:
                        jj = json.loads(rp)
                        st = str((jj.get("media") or {}).get("stream") or "")
                    except Exception:
                        st = ""
                    if st:
                        if st != stream:
                            plays.append((vlabel, st))
                        break
        url = "#".join(nm + "$" + u for nm, u in plays)

        body_text = chr(10).join(([summary] if summary else []) + info)
        acts = []
        maker = ""
        for _k in ("代码", "演员", "制作商"):
            _v = meta.get(_k) or ""
            if not _v:
                continue
            for _one in _v.split(" · "):
                _one = _one.strip()
                if not _one:
                    continue
                try:
                    _lk = self.link(_one, {"name": _one})
                except Exception:
                    _lk = _one
                if _k == "制作商":
                    maker = _lk
                else:
                    acts.append(_lk)
        acts_s = " · ".join(acts)
        diag = "h=%d code=%d" % (len(h), len(codes))
        if not plays:
            diag = diag + " resp=" + self._clean(resp)[:90]
        return {"list": [{
            "vod_id": vid,
            "vod_name": title or vid,
            "vod_pic": pic,
            "vod_remarks": "" if plays else diag,
            "vod_content": body_text,
            "vod_actor": acts_s,
            "vod_director": maker,
            "vod_play_from": "123AV",
            "vod_play_url": url,
        }]}

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "")
        if "$" in u:
            u = u.split("$")[-1]
        if u.startswith("http"):
            return {"parse": 0, "jx": 0, "playUrl": "", "url": u,
                    "header": {"User-Agent": UA, "Referer": EMBED + "/"}}
        return {"parse": 1, "jx": 0, "playUrl": "", "url": u,
                "header": {"Referer": EMBED + "/"}}

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return ".m3u8" in u or ".mp4" in u

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        import urllib.parse as _up
        if isinstance(param, str):
            text = param.strip()
            if text.startswith("http"):
                param = dict(_up.parse_qsl(_up.urlsplit(text).query))
            elif text.startswith("{"):
                import json as _json
                try:
                    param = _json.loads(text)
                except Exception:
                    param = {}
            else:
                param = dict(_up.parse_qsl(text))
        if not isinstance(param, dict):
            param = {}
        target = str(param.get("url") or "")
        if not target:
            return [404, "text/plain", b"Not Found", {}]
        hd = {"User-Agent": UA, "Referer": self.host + "/"}
        try:
            req = Request(target, headers=hd)
            ctx = self._ssl_ctx()
            if ctx is not None:
                resp = urlopen(req, timeout=25, context=ctx)
            else:
                resp = urlopen(req, timeout=25)
            data = resp.read()
            ct = (resp.headers.get("Content-Type") or "").lower()
            try:
                resp.close()
            except Exception:
                pass
        except Exception as e:
            return [500, "text/plain", ("proxy err: " + str(e)).encode("utf-8", "ignore"), {}]
        return [200, ct or "application/octet-stream", data, {}]

    def getDependence(self):
        return []

    def destroy(self):
        pass
