# -*- coding: utf-8 -*-
# Archivebate（archivebate.com）自建源 v1
# 列表：首页 home-videos（Livewire）、平台 /platform、性别 /gender、社区 /community/videos
# 详情：/watch/{id}（归档，mixdrop）、/u/watch/{id}（社区，playmogo/DoodStream）
# 播放：/watch → 解 mixdrop 的 MDCore.wurl 拿直链 mp4；
#       /u/watch → playmogo(DoodStream)，取 pass_md5 拼直链 mp4；
#                  若遇到 Turnstile 门，退交给 App 的 WebView 解析（parse=1 + click 脚本）
# 搜索：/api/v1/search → 模型 profile → 该模型的视频

import base64
import html as html_lib
import json
import random
import re
import ssl
import string
import time
from http.cookiejar import CookieJar
from urllib.parse import quote
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

HOST = "https://archivebate.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

PLATFORMS = [("stripchat", "Stripchat"), ("chaturbate", "Chaturbate"),
             ("camsoda", "Camsoda"), ("cam4", "Cam4"), ("bongacams", "BongaCams"),
             ("tiktok", "TikTok"), ("instagram", "Instagram"),
             ("onlyfans", "OnlyFans"), ("youtube", "YouTube"), ("twitch", "Twitch")]
GENDERS = [("female", "Female"), ("couple", "Couple"),
           ("male", "Male"), ("trans", "Trans")]

CATS = [{"type_id": "latest", "type_name": "最新"},
        {"type_id": "community", "type_name": "社区视频"}]
for _p, _n in PLATFORMS:
    CATS.append({"type_id": "platform:" + _p, "type_name": _n})
for _g, _n in GENDERS:
    CATS.append({"type_id": "gender:" + _g, "type_name": _n})

# DoodStream 页面的点击脚本：点开播放按钮触发 Turnstile，验证后再点播放
CLICK_JS = (
    "(function(){"
    "if(window.__abt){return}window.__abt=1;"
    "var n=0,ck=0;"
    "var t=setInterval(function(){"
    "n++;if(n>180){clearInterval(t);return;}"
    "if(!ck){var b=document.querySelector('.captcha_l');if(b){ck=1;try{b.click()}catch(e){}}}"
    "var p=document.querySelector('.vjs-big-play-button,.jw-icon-display,.jw-display-icon-container,.jw-icon-playback');"
    "if(p){try{p.click()}catch(e){}}"
    "var v=document.querySelector('video');"
    "if(v){try{v.muted=true;var q=v.play();if(q&&q.catch){q.catch(function(){})}}catch(e){}}"
    "},500);"
    "})()"
)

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
        return "ArchiveBate"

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

    # ---------- 网络 ----------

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

    def _raw(self, url, referer=None, opener=None, xhr=False, data=None, headers=None, timeout=15):
        hd = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/json,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        if referer:
            hd["Referer"] = referer
        if xhr:
            hd["X-Requested-With"] = "XMLHttpRequest"
        if headers:
            hd.update(headers)
        net = getattr(self, "net", None)
        if net is not None:
            try:
                ck = str(net.getCookie(url) or "")
                if ck:
                    hd["Cookie"] = ck
            except Exception:
                pass
        try:
            req = Request(url, data=data, headers=hd) if data is not None else Request(url, headers=hd)
            if opener is not None:
                resp = opener.open(req, timeout=timeout)
            else:
                try:
                    resp = urlopen(req, timeout=timeout)
                except Exception:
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

    # ---------- 工具 ----------

    @staticmethod
    def _clean(t):
        t = re.sub(r"<[^>]+>", " ", str(t or ""))
        t = html_lib.unescape(t.replace("&nbsp;", " "))
        return re.sub(r"\s+", " ", t).strip()

    @staticmethod
    def _b64(s):
        return base64.b64encode(str(s).encode("utf-8")).decode("ascii")

    @staticmethod
    def _json_obj(src, key):
        try:
            at = src.index('"' + key + '":')
            i = src.index("{", at)
        except Exception:
            return ""
        depth = 0
        ins = False
        esc = False
        for j in range(i, len(src)):
            c = src[j]
            if ins:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    ins = False
            else:
                if c == '"':
                    ins = True
                elif c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        return src[i:j + 1]
        return ""

    @staticmethod
    def _has_next(h):
        h = str(h or "")
        return ('rel="next"' in h) or ("nextPage(" in h) or ("Go to page" in h)

    # ---------- Livewire ----------

    def _livewire_post(self, op, page_url, html_text, component, method):
        if not html_text:
            return ""
        csrf = ""
        m = re.search(r'name="csrf-token"[^>]*content="([^"]+)"', html_text)
        if m:
            csrf = m.group(1)
        raw = ""
        for mm in re.finditer(r'wire:initial-data="([^"]+)"', html_text):
            s = html_lib.unescape(mm.group(1))
            try:
                d = json.loads(s)
            except Exception:
                continue
            if d.get("fingerprint", {}).get("name") == component:
                raw = s
                break
        if not raw:
            return ""
        fp = self._json_obj(raw, "fingerprint")
        sm = self._json_obj(raw, "serverMemo")
        if not fp or not sm:
            return ""
        body = ('{"fingerprint":' + fp + ',"serverMemo":' + sm +
                ',"updates":[{"type":"callMethod","payload":{"id":"w01","method":"' +
                method + '","params":[]}}]}')
        hd = {
            "Content-Type": "application/json",
            "X-CSRF-TOKEN": csrf,
            "X-Livewire": "true",
            "X-Requested-With": "XMLHttpRequest",
            "Origin": self.host,
            "Referer": page_url,
            "Accept": "text/html, application/xhtml+xml",
        }
        txt = self._raw(self.host + "/livewire/message/" + component, referer=page_url,
                        opener=op, data=body.encode("utf-8"), headers=hd)
        if not txt:
            return ""
        try:
            return json.loads(txt).get("effects", {}).get("html", "") or ""
        except Exception:
            return ""

    def _livewire(self, page_url, component, method):
        op = build_opener(HTTPCookieProcessor(CookieJar()))
        t = self._raw(page_url, referer=self.host + "/", opener=op)
        if not t:
            return ""
        return self._livewire_post(op, page_url, t, component, method)

    # ---------- 卡片 ----------

    def _archive_cards(self, h):
        out = []
        seen = set()
        for seg in re.split(r'<section\s+class="video_item', str(h or ""))[1:]:
            seg = seg[:4000]
            m = re.search(r'href="(?:https?://[^"/]+)?/watch/(\d+)"', seg)
            if not m:
                continue
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            dur = ""
            d = re.search(r"</svg>\s*([0-9]{1,2}(?::[0-9]{2}){1,2})\s*</span>", seg)
            if d:
                dur = d.group(1)
            pic = ""
            p = re.search(r'poster="([^"]+)"', seg)
            if p:
                pic = html_lib.unescape(p.group(1))
            if not pic:
                p = re.search(r'<source[^>]+src="([^"]+)"', seg)
                if p:
                    pic = html_lib.unescape(p.group(1))
            model = ""
            mm = re.search(r'class="-tag"[^>]*>\s*([^<]+?)\s*</a>', seg)
            if mm:
                model = self._clean(mm.group(1))
            platform = ""
            info = re.search(r"<p>\s*([^<]+?)\s*</p>", seg)
            if info:
                parts = [self._clean(x) for x in re.split(r"&middot;", info.group(1))]
                parts = [x for x in parts if x]
                if len(parts) >= 2:
                    platform = parts[1]
            name = model
            if platform:
                name = (model + " · " + platform) if model else platform
            if not name:
                name = "视频 " + vid
            out.append({"vod_id": "watch:" + vid, "vod_name": name,
                        "vod_pic": pic, "vod_remarks": dur})
        return out

    def _community_cards(self, h):
        out = []
        seen = set()
        for seg in re.split(r'<section[^>]*class="video_item community-video-card', str(h or ""))[1:]:
            seg = seg[:3000]
            m = re.search(r"/u/watch/(\d+)", seg)
            if not m:
                continue
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            dur = ""
            d = re.search(r"</svg>\s*([0-9]{1,2}(?::[0-9]{2}){1,2})\s*</span>", seg)
            if d:
                dur = d.group(1)
            pic = ""
            p = re.search(r'class="ab-community-thumb-source"[^>]*src="([^"]+)"', seg)
            if not p:
                p = re.search(r'<img[^>]+src="([^"]+)"', seg)
            if p:
                pic = html_lib.unescape(p.group(1))
            name = ""
            n = re.search(r'class="info d-flex"[^>]*>\s*<div[^>]*>\s*<a[^>]*>([^<]+)</a>', seg)
            if n:
                name = self._clean(n.group(1))
            out.append({"vod_id": "u:" + vid, "vod_name": name or ("社区视频 " + vid),
                        "vod_pic": pic, "vod_remarks": dur})
        return out

    # ---------- 列表 ----------

    def homeContent(self, filter=None):
        h = self._livewire(self.host + "/", "home-videos", "loadVideos")
        return {"class": list(CATS), "filters": {}, "list": self._archive_cards(h)}

    def homeVideoContent(self):
        h = self._livewire(self.host + "/", "home-videos", "loadVideos")
        return {"list": self._archive_cards(h)}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        t = str(tid or "").strip()
        try:
            p = int(pg)
        except Exception:
            p = 1
        if p < 1:
            p = 1
        h = ""
        lst = []
        if t == "community":
            url = self.host + "/community/videos" + ("?page=%d" % p if p > 1 else "")
            h = self._raw(url, referer=self.host + "/")
            lst = self._community_cards(h)
        elif t.startswith("gender:"):
            name = t.split(":", 1)[1]
            url = self.host + "/gender/" + self._b64(name) + ("?page=%d" % p if p > 1 else "")
            h = self._raw(url, referer=self.host + "/")
            lst = self._archive_cards(h)
        elif t.startswith("platform:"):
            name = t.split(":", 1)[1]
            url = self.host + "/platform/" + self._b64(name) + ("?page=%d" % p if p > 1 else "")
            h = self._livewire(url, "filter.platform", "load_platform_videos")
            lst = self._archive_cards(h)
        else:
            url = self.host + ("/?page=%d" % p if p > 1 else "/")
            h = self._livewire(url, "home-videos", "loadVideos")
            lst = self._archive_cards(h)
        pagecount = 99999 if self._has_next(h) else p
        return {"list": lst, "page": p, "pagecount": pagecount, "limit": len(lst), "total": 0}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip()
        try:
            p = int(pg)
        except Exception:
            p = 1
        if not kw:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}
        url = self.host + "/api/v1/search?query=" + quote(kw) + "&page=%d" % p
        txt = self._raw(url, referer=self.host + "/", xhr=True, headers={"Accept": "application/json"})
        data = []
        pagecount = 1
        try:
            j = json.loads(txt)
            data = j.get("data") or []
            meta = j.get("meta") or {}
            try:
                pagecount = max(1, int(meta.get("last_page") or 1))
            except Exception:
                pass
        except Exception:
            data = []
        out = []
        seen = set()
        for it in data:
            try:
                user = str(it.get("username") or "").strip()
            except Exception:
                continue
            if not user or user.lower() in seen:
                continue
            seen.add(user.lower())
            platform = str(it.get("platform") or "")
            gender = str(it.get("gender") or "")
            pic = str(it.get("default_thumbnail") or "")
            remark = " · ".join([x for x in (platform, gender) if x])
            out.append({"vod_id": "profile:" + user, "vod_name": user,
                        "vod_pic": pic, "vod_remarks": remark})
        return {"list": out, "page": p, "pagecount": pagecount, "limit": len(out), "total": 0}

    # ---------- 详情 ----------

    def _model_cards(self, user, limit=80):
        """演员主页视频列表，最多取 limit 条（每页 40，翻到第 2 页）"""
        cards = []
        seen = set()
        for pno in (1, 2):
            url = self.host + "/profile/" + quote(user)
            if pno > 1:
                url += "?page=%d" % pno
            vh = self._livewire(url, "profile.model-videos", "load_profile_videos")
            cs = self._archive_cards(vh)
            if not cs:
                break
            added = 0
            for c in cs:
                if c["vod_id"] in seen:
                    continue
                seen.add(c["vod_id"])
                cards.append(c)
                added += 1
                if len(cards) >= limit:
                    return cards
            if len(cs) < 40 or added == 0:
                break
        return cards

    def detailContent(self, ids):
        vid = ""
        try:
            if ids:
                vid = str(ids[0])
        except Exception:
            vid = str(ids or "")
        if vid.startswith("profile:"):
            return self._detail_profile(vid[8:])
        if vid.startswith("u:"):
            return self._detail_community(vid[2:])
        wid = vid.split(":", 1)[1] if vid.startswith("watch:") else vid
        return self._detail_watch(wid)

    def _detail_watch(self, wid):
        wid = re.sub(r"\D", "", str(wid))
        if not wid:
            return {"list": []}
        h = self._raw(self.host + "/watch/" + wid, referer=self.host + "/")
        if not h:
            return {"list": [], "msg": "详情页获取失败"}
        title = ""
        m = re.search(r'<meta[^>]*property="og:title"[^>]*content="([^"]+)"', h)
        if m:
            title = self._clean(m.group(1))
        title = re.sub(r"\s*(webcam recordings|Archivebate|,).*$", "", title).strip()

        pic = ""
        m = re.search(r'<meta[^>]*property="og:image"[^>]*content="([^"]+)"', h)
        if m:
            pic = html_lib.unescape(m.group(1))

        model = ""
        m = re.search(r'/profile/([^"/?#]+)"[^>]*class="m-0"', h)
        if m:
            model = html_lib.unescape(m.group(1))

        date = ""
        platform = ""
        views = ""
        m = re.search(r"<p>\s*(\d{1,2}\.\d{1,2}\.\d{2,4})\s*&middot;\s*([^<&]+?)\s*&middot;\s*<small>\s*([^<]*?)\s*</small>", h, re.S)
        if m:
            date = m.group(1).strip()
            platform = self._clean(m.group(2))
            views = self._clean(m.group(3))

        year = ""
        if date:
            ps = date.split(".")
            if len(ps) == 3:
                yy = ps[2]
                year = ("20" + yy) if len(yy) == 2 else yy

        name = ""
        if model and platform:
            name = model + " · " + platform
        elif model:
            name = model
        elif title:
            name = title
        else:
            name = "视频 " + wid

        remark = " · ".join([x for x in (date, views) if x])
        content = " · ".join([x for x in (platform, date, views) if x])
        header_info = " · ".join([x for x in (platform, date, views, model) if x])
        if header_info:
            content = "Archivebate 归档录像 · " + header_info

        # 选集 = 该演员主页第一页的全部视频（当前视频置顶）
        eps = []
        seen = set()
        cur_dur = ""
        others = []
        if model:
            others = self._model_cards(model)
        for c in others:
            if c["vod_id"] == "watch:" + wid and not cur_dur:
                cur_dur = c.get("vod_remarks") or ""
        eps.append(("▶ " + (cur_dur or "当前")) + "$watch:" + wid)
        seen.add(wid)
        i = 0
        for c in others:
            oid = c["vod_id"].split(":", 1)[-1]
            if oid in seen:
                continue
            seen.add(oid)
            i += 1
            nm = (c.get("vod_remarks") or ("视频%d" % i))
            eps.append(("%d. %s" % (i, nm)) + "$" + c["vod_id"])
        play_url = "#".join(eps)

        return {"list": [{
            "vod_id": "watch:" + wid,
            "vod_name": name,
            "vod_pic": pic,
            "vod_remarks": remark,
            "type_name": platform,
            "vod_year": year,
            "vod_actor": model,
            "vod_director": platform,
            "vod_content": content,
            "vod_play_from": "在线播放",
            "vod_play_url": play_url,
        }]}

    def _detail_community(self, vid):
        vid = re.sub(r"\D", "", str(vid))
        if not vid:
            return {"list": []}
        h = self._raw(self.host + "/u/watch/" + vid, referer=self.host + "/")
        if not h:
            return {"list": [], "msg": "详情页获取失败"}
        title = ""
        m = re.search(r'<h3[^>]*>\s*([\s\S]{1,200}?)\s*</h3>', h)
        if m:
            title = self._clean(m.group(1))
        date = ""
        platform = ""
        uploader = ""
        m = re.search(r"<p>\s*(\d{1,2}\.\d{1,2}\.\d{2,4})\s*&middot;\s*([^<&]+?)\s*&middot;\s*([^<]+?)\s*</p>", h, re.S)
        if m:
            date = m.group(1).strip()
            platform = self._clean(m.group(2))
            uploader = self._clean(m.group(3))
        uploader_id = ""
        m = re.search(r"/community/uploaders/(\d+)", h)
        if m:
            uploader_id = m.group(1)

        year = ""
        if date:
            ps = date.split(".")
            if len(ps) == 3:
                yy = ps[2]
                year = ("20" + yy) if len(yy) == 2 else yy

        pic = ""
        m = re.search(r'<iframe[^>]*src="([^"]+)"', h)
        src = html_lib.unescape(m.group(1)) if m else ""
        if src:
            e = self._raw(src, referer=self.host + "/")
            mm = re.search(r'<meta[^>]*(?:property|name)="og:image"[^>]*content="([^"]+)"', e or "")
            if mm:
                pic = html_lib.unescape(mm.group(1))

        remark = " · ".join([x for x in (date, platform) if x])
        content = "Archivebate 社区投稿 · " + " · ".join([x for x in (platform, date, uploader) if x])

        # 选集 = 同一上传者的社区视频（当前置顶）
        others = []
        if uploader_id:
            seen_u = set()
            for pno in (1, 2):
                up_url = self.host + "/community/uploaders/" + uploader_id
                if pno > 1:
                    up_url += "?page=%d" % pno
                up_h = self._raw(up_url, referer=self.host + "/")
                cs = self._community_cards(up_h)
                for c in cs:
                    if c["vod_id"] in seen_u:
                        continue
                    seen_u.add(c["vod_id"])
                    others.append(c)
                    if len(others) >= 80:
                        break
                if len(others) >= 80 or len(cs) < 40:
                    break
        eps = ["▶ 当前$u:" + vid]
        seen = set([vid])
        i = 0
        for c in others:
            oid = c["vod_id"].split(":", 1)[-1]
            if oid in seen:
                continue
            seen.add(oid)
            i += 1
            nm = c.get("vod_remarks") or ("视频%d" % i)
            eps.append((("%d. %s" % (i, nm)) + "$" + c["vod_id"]))
        play_url = "#".join(eps)

        return {"list": [{
            "vod_id": "u:" + vid,
            "vod_name": title or ("社区视频 " + vid),
            "vod_pic": pic,
            "vod_remarks": remark,
            "type_name": platform,
            "vod_year": year,
            "vod_actor": uploader,
            "vod_content": content,
            "vod_play_from": "在线播放",
            "vod_play_url": play_url,
        }]}

    def _detail_profile(self, username):
        user = str(username or "").strip()
        if not user:
            return {"list": []}
        page = self.host + "/profile/" + quote(user)
        op = build_opener(HTTPCookieProcessor(CookieJar()))
        t = self._raw(page, referer=self.host + "/", opener=op)
        if not t:
            return {"list": [], "msg": "主页获取失败"}

        pic = ""
        platform = ""
        gender = ""
        info = self._livewire_post(op, page, t, "profile.model-profile", "load_profile")
        if info:
            m = re.search(r'<img[^>]+src="([^"]+)"[^>]*class="s_avatar"', info)
            if m:
                pic = html_lib.unescape(m.group(1))
            m = re.search(r'class="platform"[\s\S]{0,300}?<span>([^<]+)</span>', info)
            if m:
                platform = self._clean(m.group(1))
            m = re.search(r'class="gender"[^>]*>\s*([^<]+?)\s*<', info)
            if m:
                gender = self._clean(m.group(1))

        cards = self._model_cards(user)

        eps = []
        for i, c in enumerate(cards):
            nm = (c.get("vod_remarks") or "").strip() or ("视频%d" % (i + 1))
            eps.append(nm + "$" + c["vod_id"])
        play_url = "#".join(eps)

        remark = " · ".join([x for x in (platform, gender) if x])
        content = "Archivebate 模型主页 · " + " · ".join([x for x in (platform, gender) if x])
        return {"list": [{
            "vod_id": "profile:" + user,
            "vod_name": user,
            "vod_pic": pic,
            "vod_remarks": remark,
            "type_name": platform,
            "vod_actor": user,
            "vod_content": content,
            "vod_play_from": "在线播放",
            "vod_play_url": play_url,
        }]}

    # ---------- 播放 ----------

    def playerContent(self, flag, id, vipFlags=None):
        u = str(id or "")
        if u.startswith("u:"):
            return self._play_community(u[2:])
        wid = u.split(":", 1)[1] if u.startswith("watch:") else u
        return self._play_watch(wid)

    def _play_watch(self, wid):
        wid = re.sub(r"\D", "", str(wid))
        h = self._raw(self.host + "/watch/" + wid, referer=self.host + "/")
        src = ""
        m = re.search(r'<iframe[^>]*src="([^"]+)"', h or "")
        if m:
            src = html_lib.unescape(m.group(1))
        if not src:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": "",
                    "header": {"User-Agent": UA}}
        if "mixdrop" in src or "mxdrop" in src:
            url = self._mixdrop(src)
            if url:
                ref = "/".join(src.split("/")[:3]) + "/"
                return {"parse": 0, "jx": 0, "playUrl": "", "url": url,
                        "header": {"User-Agent": UA, "Referer": ref}}
        url = self._dood(src)
        if url:
            base = "/".join(src.split("/")[:3]) + "/"
            return {"parse": 0, "jx": 0, "playUrl": "", "url": url,
                    "header": {"User-Agent": UA, "Referer": base}}
        return {"parse": 1, "jx": 0, "playUrl": "", "url": src, "click": CLICK_JS,
                "header": {"User-Agent": UA, "Referer": self.host + "/"}}

    def _play_community(self, vid):
        vid = re.sub(r"\D", "", str(vid))
        h = self._raw(self.host + "/u/watch/" + vid, referer=self.host + "/")
        src = ""
        m = re.search(r'<iframe[^>]*src="([^"]+)"', h or "")
        if m:
            src = html_lib.unescape(m.group(1))
        if not src:
            return {"parse": 0, "jx": 0, "playUrl": "", "url": "",
                    "header": {"User-Agent": UA}}
        url = self._dood(src)
        if url:
            base = "/".join(src.split("/")[:3]) + "/"
            return {"parse": 0, "jx": 0, "playUrl": "", "url": url,
                    "header": {"User-Agent": UA, "Referer": base}}
        return {"parse": 1, "jx": 0, "playUrl": "", "url": src, "click": CLICK_JS,
                "header": {"User-Agent": UA, "Referer": self.host + "/"}}

    def _dood(self, embed_url):
        """DoodStream（playmogo 等）：取 pass_md5 地址后拼随机串取 mp4 直链；遇到 Turnstile 门返回空串。"""
        h = self._raw(embed_url, referer=self.host + "/")
        if not h:
            return ""
        m = re.search(r"['\"](/pass_md5/[^'\"]+)['\"]", h)
        if not m:
            return ""
        base = "/".join(embed_url.split("/")[:3])
        data = self._raw(base + m.group(1), referer=embed_url).strip()
        if not data.startswith("http"):
            return ""
        code = embed_url.rstrip("/").split("/")[-1].split("?")[0]
        rnd = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(10))
        return data + rnd + "?token=" + code + "&expiry=" + str(int(time.time() * 1000))

    def _mixdrop(self, embed_url):
        h = self._raw(embed_url, referer="https://mixdrop.ag/")
        if not h:
            h = self._raw(embed_url, referer=self.host + "/")
        if not h:
            return ""
        m = re.search(r"eval\(function\(p,a,c,k,e,d\)\{.*?\}\('(.*?)',(\d+),(\d+),'(.*?)'\.split\('\|'\)", h, re.S)
        if not m:
            w = re.search(r'MDCore\.wurl="([^"]+)"', h)
            return self._norm_url(w.group(1)) if w else ""
        p = m.group(1)
        k = m.group(4).split("|")

        def repl(mm):
            try:
                i = int(mm.group(0))
            except Exception:
                return mm.group(0)
            if 0 <= i < len(k) and k[i]:
                return k[i]
            return mm.group(0)

        out = re.sub(r"\b\d+\b", repl, p)
        w = re.search(r'MDCore\.wurl="([^"]+)"', out)
        if not w:
            return ""
        return self._norm_url(w.group(1))

    @staticmethod
    def _norm_url(u):
        u = html_lib.unescape(str(u or "")).strip()
        if u.startswith("//"):
            u = "https:" + u
        return u if u.startswith("http") else ""

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return ".m3u8" in u or ".mp4" in u
