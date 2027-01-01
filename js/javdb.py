# -*- coding: utf-8 -*-
"""JavDB（javdb 无 CF 镜像）自建源 v3 — 纯标准库。

镜像站无 Cloudflare；裸 / 会先出「继续访问」跳转页（HTTP 500，点击后写 cookie
x-index-auth=authed 再跳 /enter）；源里不走 /enter，带 cookie 直接打 /?locale=zh。
所有镜像同为 x99dh 发布域下的同一站群（发布页「成人影片数据库」条目）。

列表  /?vft=..&vst=..&page=N
        vft: 0=全部 1=含磁链 2=含字幕 3=含短评
        vst: 1=发布日期排序 2=磁链更新排序
        （裸 /?page=N 不带 vft 在部分镜像返回空列表，所有分类一律带 vft；
          「最近更新」= vft=1&vst=2，与原来的「磁链更新」同一个列表，故合并）
        type_id 不能用 "home"：FongMi 的 TypeFragment.isHome() 把 typeId=="home"
        当首页推荐 tab，只取 homeContent.list（本源为空），不调 categoryContent。
排行  /rankings/movies?p=daily|weekly|monthly&t=censored|western|anime
        （t=uncensored、fc2 要登录，跳过）
搜索  /search?q=xxx&page=N
详情  /v/{hash}   title/番号/日期/时长/导演/片商/系列/评分/类别/演员
磁链  #magnets-content → div.item[data-type="magnet"] → a[href^="magnet:"]

防失效：域名池（种子 + 页面自学习 + self.local 持久化 + 发布页/优选测速）
  1) 候选顺序：上次成功域名 → 上次最快域名 → 发布页池 → 自学习池 → 种子 → ext 传入
  2) 任一请求失败自动换下一个候选；成功后回写 last / pool
  3) 成功页面里提取 data-domain 与页内 javdb 域名加入池，换域名不用改代码
  4) 域名发布页（x99dh.github.io，备 99dh.ws / 99dh.site）：
     页面内嵌 base64(percent JSON)，其中「成人影片数据库」条目的 urls 就是 javdb 当前全部镜像，
     每项带 testUrl（/status.html 返回 ok）；并发测延迟取最快的（发布页的「优选访问」同款逻辑）
  5) 全部失败时列表给一张诊断卡（一行短串）
"""

import base64
import html as html_lib
import json
import re
import ssl
import threading
import time
from urllib.error import HTTPError
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
COOKIE = "x-index-auth=authed; locale=zh"
SEED = ["https://javdb02.com", "https://javdb01.net", "https://javdb.pw",
        "https://javdb.nl", "https://javdb1.art", "https://javdb1.sbs",
        "https://javdb1.top", "https://javdb.sbs", "https://javdb.icu"]
# 域名发布页（x99dh 导航：GitHub Pages 每天多次从 source.url 同步；另两个是同一份镜像）
PUBLISH = ["https://x99dh.github.io/", "https://99dh.ws/", "https://99dh.site/"]
PUB_TTL = 12 * 3600  # 发布页域名池缓存 12h
FAST_TTL = 12 * 3600  # 优选测速结果缓存 12h

# type_id → (显示名, 路径模板（%d = 页码）)
CATS = [
    ("latest", "最近更新", "/?vft=1&vst=2&page=%d"),
    ("release", "最新发布", "/?vft=1&vst=1&page=%d"),
    ("sub", "含字幕", "/?vft=2&page=%d"),
    ("review", "含短评", "/?vft=3&page=%d"),
    ("all", "全部", "/?vft=0&page=%d"),
    ("rank_c_d", "有码日榜", "/rankings/movies?p=daily&t=censored&page=%d"),
    ("rank_c_w", "有码周榜", "/rankings/movies?p=weekly&t=censored&page=%d"),
    ("rank_c_m", "有码月榜", "/rankings/movies?p=monthly&t=censored&page=%d"),
    ("rank_w_w", "欧美周榜", "/rankings/movies?p=weekly&t=western&page=%d"),
    ("rank_a_w", "动漫周榜", "/rankings/movies?p=weekly&t=anime&page=%d"),
]
PATH_MAP = dict((c[0], c[2]) for c in CATS)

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
        self._base = ""
        self._err = ""
        self._extra = []
        self._ctx = None

    def getName(self):
        return "JavDB"

    def init(self, extend=""):
        self._base = ""
        self._err = ""
        self._extra = []
        for x in str(extend or "").replace(";", ",").split(","):
            x = x.strip().rstrip("/")
            if x.startswith("http"):
                self._extra.append(x)

    # ---------- 基础工具 ----------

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

    @staticmethod
    def _clean(t):
        t = html_lib.unescape(str(t or ""))
        t = re.sub(r"<[^>]+>", " ", t)
        return " ".join(t.split())

    @staticmethod
    def _bad(h):
        """无效页：空 / 太短 / 首页「继续访问」跳转页 / 404 页。"""
        s = str(h or "")
        if len(s) < 2000:
            return True
        if "頁面未找到" in s or "页面未找到" in s:
            return True
        return ("continueBtn" in s) or ("x-index-auth" in s) or ("站点维护中" in s)

    def _local_get(self, k, d=""):
        try:
            v = self.local.get(k)
            return "" if v is None else str(v)
        except Exception:
            return d

    def _local_set(self, k, v):
        try:
            self.local.set(k, v)
        except Exception:
            pass

    # ---------- 域名池（防失效） ----------

    def _candidates(self):
        arr = []

        def add(x):
            x = str(x or "").strip().rstrip("/")
            if not x:
                return
            if not x.startswith("http"):
                x = "https://" + x
            if x not in arr:
                arr.append(x)

        add(self._local_get("last"))
        add(self._local_get("fast"))
        for x in self._pub_hosts():
            add(x[0])
        try:
            for x in json.loads(self._local_get("pool") or "[]"):
                add(x)
        except Exception:
            pass
        for x in self._extra:
            add(x)
        for x in SEED:
            add(x)
        return arr

    # ---- 发布页（x99dh 导航）：域名发布 + 优选测速 ----

    def _raw_get(self, url, timeout=8):
        """裸请求（发布页 / 测速用，不带 cookie、不判页面）。"""
        hd = {"User-Agent": UA, "Cache-Control": "no-cache",
              "Accept": "*/*"}
        try:
            req = Request(url, headers=hd)
            ctx = self._ssl()
            r = urlopen(req, timeout=timeout, context=ctx) if ctx else urlopen(req, timeout=timeout)
            b = r.read()
            try:
                r.close()
            except Exception:
                pass
            return b.decode("utf-8", "ignore")
        except HTTPError as e:
            try:
                return e.read().decode("utf-8", "ignore")
            except Exception:
                return ""
        except Exception:
            return ""

    @staticmethod
    def _pub_parse(h):
        """x99dh 发布页 → [(base, testUrl)]（页面里 encodedData = base64(percent JSON)）。"""
        s = str(h or "")
        if "encodedData" not in s:
            return []
        m = re.search(r"encodedData\s*=\s*['\"]([^'\"]+)['\"]", s)
        if not m:
            return []
        try:
            raw = base64.b64decode(m.group(1) + "==").decode("utf-8", "ignore")
            data = json.loads(unquote(raw))
        except Exception:
            return []
        out = []
        for it in (data if isinstance(data, list) else []):
            if not isinstance(it, dict):
                continue
            if "javdb" not in json.dumps(it, ensure_ascii=False).lower():
                continue
            for x in (it.get("urls") or []):
                if not isinstance(x, dict):
                    continue
                t = str(x.get("testUrl") or "")
                u = str(x.get("url") or "")
                mm = re.match(r"https?://([^/]+)", t or u)
                if not mm:
                    continue
                base = "https://" + mm.group(1)
                test = t or (base + "/status.html")
                if (base, test) not in out:
                    out.append((base, test))
        return out

    def _pub_hosts(self, force=False):
        """发布页的 javdb 镜像列表（local 缓存 12h）。"""
        now = int(time.time())
        try:
            age = now - int(self._local_get("pub_time") or 0)
        except Exception:
            age = 999999
        if not force and 0 <= age < PUB_TTL:
            try:
                cached = json.loads(self._local_get("pub_hosts") or "[]")
                if cached:
                    return [(x[0], x[1]) for x in cached if len(x) == 2]
            except Exception:
                pass
        for p in PUBLISH:
            h = self._raw_get(p, timeout=12)
            arr = self._pub_parse(h)
            if arr:
                self._local_set("pub_time", str(now))
                self._local_set("pub_hosts", json.dumps(arr, ensure_ascii=False))
                return arr
        try:
            cached = json.loads(self._local_get("pub_hosts") or "[]")
            return [(x[0], x[1]) for x in cached if len(x) == 2]
        except Exception:
            return []

    def _fastest(self, plist):
        """并测各镜像 status.html 的延迟，返回最快的 base（发布页「优选访问」同款）。"""
        res = []

        def worker(base, test):
            t0 = time.time()
            u = test + ("&" if "?" in test else "?") + "ts=%d" % int(t0 * 1000)
            if self._raw_get(u, timeout=8).strip() == "ok":
                res.append(((time.time() - t0) * 1000.0, base))

        ths = []
        for base, test in plist[:12]:
            try:
                th = threading.Thread(target=worker, args=(base, test))
                th.daemon = True
                th.start()
                ths.append(th)
            except Exception:
                pass
        if ths:
            for th in ths:
                try:
                    th.join(9)
                except Exception:
                    pass
        else:
            for base, test in plist[:12]:
                worker(base, test)
        if not res:
            return ""
        res.sort()
        return res[0][1]

    @staticmethod
    def _learn(html, base):
        """从成功页面里学新域名：data-domain + 页内所有 javdb 域链接。"""
        found = []
        h = str(html or "")

        def add(u):
            u = (u or "").strip().rstrip("/").split("/")[0]
            if not u.startswith("http"):
                u = "https://" + u
            host = u.replace("https://", "").replace("http://", "").lower()
            if "javdb" not in host or "." not in host:
                return
            if u not in found:
                found.append(u)

        for m in re.finditer(r'data-domain="(https?://[^"]+)"', h):
            add(m.group(1))
        for m in re.finditer(r"https?://[a-zA-Z0-9.-]*javdb[a-zA-Z0-9.-]+", h):
            add(m.group(0))
        if base:
            add(base)
        return found

    def _remember(self, base, found=None):
        pool = []
        try:
            old = json.loads(self._local_get("pool") or "[]")
        except Exception:
            old = []
        for x in list(found or []) + [base] + list(old):
            x = str(x or "").strip().rstrip("/")
            if x.startswith("http") and x not in pool:
                pool.append(x)
        self._local_set("last", base)
        self._local_set("pool", json.dumps(pool[:24]))

    # ---------- 网络 ----------

    def _fetch(self, url):
        hd = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Cookie": COOKIE,
            "Referer": (self._base or SEED[0]) + "/",
        }
        try:
            req = Request(url, headers=hd)
            ctx = self._ssl()
            if ctx:
                r = urlopen(req, timeout=20, context=ctx)
            else:
                r = urlopen(req, timeout=20)
            b = r.read()
            code = getattr(r, "status", 200)
            try:
                r.close()
            except Exception:
                pass
            return code, b.decode("utf-8", "ignore")
        except HTTPError as e:
            try:
                return e.code, e.read().decode("utf-8", "ignore")
            except Exception:
                return e.code, ""
        except Exception:
            return 0, ""

    def _probe(self, base):
        for path in ("/?locale=zh",):
            code, h = self._fetch(base + path)
            if not self._bad(h):
                return h
        return ""

    def _discover(self):
        # 1) 上次成功 / 上次测速最快（先用缓存直连，最快）
        for b in (self._local_get("last"), self._local_get("fast")):
            if b and self._probe(b):
                self._base = b
                self._remember(b, [])
                return b
        # 2) 发布页：拉当前镜像列表 → 并发测延迟 → 取最快
        plist = self._pub_hosts()
        if plist:
            fast = self._fastest(plist)
            if fast:
                self._base = fast
                self._local_set("fast", fast)
                self._remember(fast, [])
                return fast
        # 3) 其余候选逐个探测
        tried = []
        for base in self._candidates():
            h = self._probe(base)
            if h:
                self._base = base
                self._remember(base, self._learn(h, base))
                return base
            tried.append(base.split("//")[-1])
        self._err = "域名全失效:" + ",".join(tried[:4])
        return ""

    def _get(self, path):
        """按候选顺序抓 path（/ 开头）；失败换域，成功后回写 last/pool。"""
        if "locale=" not in path:
            path += ("&" if "?" in path else "?") + "locale=zh"
        if not self._base:
            self._discover()
        order = [self._base] if self._base else []
        for b in self._candidates():
            if b not in order:
                order.append(b)
        tried = []
        for b in order:
            code, h = self._fetch(b + path)
            if not self._bad(h):
                if b != self._base:
                    self._base = b
                self._remember(b, self._learn(h, b))
                self._err = ""
                return h
            if code == 404:
                # 域名是好的，只是这个资源不存在（别再去撞其它域）
                self._base = b
                self._err = "404"
                return ""
            tried.append(b.split("//")[-1])
        self._base = ""
        self._err = "域名全失效:" + ",".join(tried[:4])
        return ""

    def _diag(self):
        return (self._err or "ok")[:40]

    # ---------- 列表解析 ----------

    def _cards(self, h):
        hs = str(h or "")
        out, seen = [], set()
        marks = [m.start() for m in re.finditer(r'<div[^>]*class="item[^"]*"[^>]*>', hs)]
        for i, s in enumerate(marks):
            e = marks[i + 1] if i + 1 < len(marks) else len(hs)
            seg = hs[s:min(e, s + 3000)]
            am = re.search(r'href="(/v/[A-Za-z0-9]+)"', seg)
            if not am:
                continue
            vid = am.group(1)[3:]
            if vid in seen:
                continue
            seen.add(vid)
            tm = re.search(r'<div class="video-title">([\s\S]*?)</div>', seg)
            name = self._clean(tm.group(1)) if tm else vid
            im = re.search(r'<img[^>]+src="([^"]+)"', seg) \
                or re.search(r'<img[^>]+data-src="([^"]+)"', seg)
            pic = html_lib.unescape(im.group(1)) if im else ""
            dm = re.search(r'<div class="meta">\s*([^<]*?)\s*</div>', seg)
            date = self._clean(dm.group(1)) if dm else ""
            sm = re.search(r'<div class="score">[\s\S]{0,500}?([\d.]+)分', seg)
            score = sm.group(1) if sm else ""
            tl = re.search(r'<div class="tags has-addons">([\s\S]{0,500}?)</div>', seg)
            tags = []
            if tl:
                tags = [self._clean(x) for x in re.findall(r'<span class="tag[^"]*"[^>]*>([^<]+)</span>', tl.group(1))]
            remark = " · ".join([t for t in tags if t]) or (("%s分" % score) if score else "")
            out.append({
                "vod_id": vid,
                "vod_name": name or vid,
                "vod_pic": pic,
                "vod_remarks": remark,
                "vod_year": date[:4] if date else "",
            })
        return out

    # ---------- 入口 ----------

    def homeContent(self, filter=None):
        cls = [{"type_id": c[0], "type_name": c[1]} for c in CATS]
        return {"class": cls, "filters": {}, "list": []}

    def homeVideoContent(self):
        return {"list": []}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        tid = str(tid or "latest")
        page = int(pg) if str(pg).isdigit() else 1
        fmt = PATH_MAP.get(tid) or PATH_MAP["latest"]
        h = self._get(fmt % page)
        cards = self._cards(h)
        if not h:
            cards = [{
                "vod_id": "diag",
                "vod_name": "JavDB 域名失效",
                "vod_pic": "",
                "vod_remarks": self._diag(),
            }]
        return {"list": cards, "page": page, "pagecount": 999,
                "limit": len(cards), "total": len(cards) or 999999}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        if not kw:
            return {"list": []}
        page = int(pg) if str(pg).isdigit() else 1
        h = self._get("/search?q=%s&page=%d" % (quote(kw), page))
        cards = self._cards(h)
        return {"list": cards, "page": page, "pagecount": 999,
                "limit": len(cards), "total": len(cards)}

    # ---------- 详情 ----------

    def _field(self, h, name):
        m = re.search(r'<strong>\s*%s\s*[:：]\s*</strong>([\s\S]{0,900}?)</div>' % name, h)
        if not m:
            return ""
        return self._clean(m.group(1))

    def _magnets(self, h):
        i = str(h or "").find('id="magnets-content"')
        seg = str(h)[i:] if i >= 0 else ""
        if not seg:
            return []
        marks = list(re.finditer(r'<div class="item[^"]*"[^>]*data-type="magnet"[^>]*>', seg))
        out = []
        for i, m in enumerate(marks):
            e = marks[i + 1].start() if i + 1 < len(marks) else m.start() + 3000
            chunk = seg[m.start():min(e, m.start() + 3000)]
            chunk = chunk.split('id="magnet-help-modal"')[0]
            mm = re.search(r'href="(magnet:[^"]+)"', chunk)
            if not mm:
                continue
            url = html_lib.unescape(mm.group(1))
            size = re.search(r'<span class="meta">\s*([^<]*?)\s*</span>', chunk)
            dt = re.search(r'<span class="time">([^<]*)</span>', chunk)
            tg = [self._clean(x) for x in
                  re.findall(r'<span class="tag[^"]*"[^>]*>([^<]+)</span>', chunk)]
            parts = [self._clean(size.group(1)) if size else ""] + tg + \
                    [self._clean(dt.group(1)) if dt else ""]
            label = " · ".join([x for x in parts if x])
            label = re.sub(r"[#$]", " ", label).strip() or ("磁链%d" % (i + 1))
            out.append((label, url))
            if len(out) >= 30:
                break
        return out

    def detailContent(self, ids):
        vid = str(ids[0] if ids else "").strip()
        if "?" in vid:
            vid = vid.split("?")[0]
        if vid.startswith("/v/"):
            vid = vid[3:]
        if not vid:
            return {"list": []}
        h = self._get("/v/" + quote(vid))
        if not h:
            if self._err == "404":
                return {"list": []}
            return {"list": [{
                "vod_id": vid, "vod_name": "JavDB", "vod_pic": "",
                "vod_content": "详情获取失败 " + self._diag(),
                "vod_play_from": "", "vod_play_url": "",
            }]}
        tm = re.search(r'<h2 class="title[^"]*">([\s\S]*?)</h2>', h)
        title = self._clean(tm.group(1)) if tm else vid
        if not title:
            title = vid

        code = self._field(h, "番号")
        date = self._field(h, "日期")
        dur = self._field(h, "时长")
        director = self._field(h, "导演")
        maker = self._field(h, "片商")
        series = self._field(h, "系列")
        score = self._field(h, "评分")
        cats = self._field(h, "类别")
        actors = self._field(h, "演员")

        cats = re.sub(r"\s*,\s*", "、", cats).strip("、 ")
        actors = re.sub(r"\s*,\s*", " / ", actors).strip(" /")

        pic = ""
        pm = re.search(r'<img[^>]+class="video-cover"[^>]+src="([^"]+)"', h) \
            or re.search(r'<img[^>]+src="([^"]+)"[^>]+class="video-cover"', h)
        if pm:
            pic = html_lib.unescape(pm.group(1))

        mags = self._magnets(h)
        eps = ["%s$%s" % (lb, u) for lb, u in mags]
        play_url = "#".join(eps)

        score_short = ""
        sm = re.search(r'([\d.]+)\s*分', score or "")
        if sm:
            score_short = sm.group(1) + "分"
        remarks = " · ".join([x for x in (dur, score_short) if x])

        info = []
        if cats:
            info.append("类别：" + cats)
        if series:
            info.append("系列：" + series)
        if maker:
            info.append("片商：" + maker)
        if director:
            info.append("导演：" + director)
        if score:
            info.append("评分：" + score)
        if dur:
            info.append("时长：" + dur)
        if date:
            info.append("发行：" + date)
        if not mags:
            info.append("该影片暂无网友分享磁链")
        content = "\n".join(info)

        return {"list": [{
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": pic,
            "vod_remarks": remarks,
            "type_name": series or (cats.split("、")[0] if cats else ""),
            "vod_year": date[:4] if date else "",
            "vod_actor": actors,
            "vod_director": maker or director,
            "vod_content": content,
            "vod_play_from": "磁力播放" if mags else "",
            "vod_play_url": play_url,
        }]}

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "")
        if "$" in u:
            u = u.split("$")[-1]
        u = html_lib.unescape(u).strip()
        return {"parse": 1, "jx": 0, "playUrl": "", "url": u,
                "header": {"User-Agent": UA, "Referer": (self._base or SEED[0]) + "/"}}

    def isVideoFormat(self, url):
        return False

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
