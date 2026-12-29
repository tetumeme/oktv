# -*- coding: utf-8 -*-
"""账号管理（登录管理源）— 纯标准库。

结构：
  首页分类   总表 / 网站设置
  总表       各站点卡片（网站图标 + 已登录/未登录）
  网站设置   各站点「XXX 设置」条目 → 点进去是操作菜单
  操作       登录 / 重新登录 / 手动填CK / 复制CK / 退出登录

登录方式：
  - 有 api_login 的站点（MissAV）：弹窗填邮箱密码，爬虫直接 POST 登录接口，
    成功后把登录 cookie 存进 App 共享 CookieManager 并记登录状态。
  - 其余站点：弹 WebView 打开登录页，登录后返回，点「手动填CK」保存
    （该操作会自动读取当前网页 cookie，也支持手动粘贴 Cookie 串）。

站点配置字段：
  key / name / home（站点根）/ login（登录页）/ api_login（可选登录接口）
  logout（可选登出地址）/ hosts（cookie 需要同步写入的域名列表，默认 [home]）
  icon（自定义图标，默认用 favicon）/ desc（说明）/ keys（登录态 cookie 名，仅作提示）
"""

import json
import re

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def __init__(self):
            pass


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")

SITES = [
    {
        "key": "missav",
        "icon": "https://missav.mrst.one/img/favicon.png",
        "name": "MissAV",
        "home": "https://missav.mrst.one",
        "login": "https://missav.mrst.one/cn/saved",
        "api_login": "/cn/api/login",
        "logout": "/cn/logout",
        "hosts": ["https://missav.mrst.one", "https://missav.media", "https://missav.ws"],
        "keys": ["missav_session"],
        "desc": "登录后可同步收藏与观看记录",
    },
    {
        "key": "javdb",
        "icon": "https://javdb.com/favicon-32x32.png",
        "name": "JavDB",
        "home": "https://javdb.com",
        "login": "https://javdb.com/login",
        "hosts": ["https://javdb.com"],
        "keys": ["_jdb_session"],
        "desc": "网页登录（需图形验证码），登录后返回点「手动填CK」保存",
    },
    {
        "key": "archivebate",
        "icon": "https://archivebate.com/logo/app.ico",
        "name": "ArchiveBate",
        "home": "https://archivebate.com",
        "login": "https://archivebate.com/login",
        "hosts": ["https://archivebate.com"],
        "keys": ["archivebate_session"],
        "desc": "网页登录，登录后返回点「手动填CK」保存",
    },
    {
        "key": "pornhub",
        "icon": "https://ei.phncdn.com/www-static/favicon.ico",
        "name": "Pornhub",
        "home": "https://cn.pornhub.com",
        "login": "https://cn.pornhub.com/login",
        "hosts": ["https://cn.pornhub.com"],
        "desc": "网页登录（需验证码），登录后返回点「手动填CK」保存",
    },
    {
        "key": "jable",
        "icon": "https://jable.tv/favicon.ico",
        "name": "Jable",
        "home": "https://jable.tv",
        "login": "https://jable.tv/",
        "hosts": ["https://jable.tv"],
        "desc": "网页登录，登录后返回点「手动填CK」保存（源在 WebView 中自带 cookie）",
    },
    {
        "key": "18av",
        "icon": "https://18av.mm-cg.com/favicon.ico",
        "name": "18AV",
        "home": "https://18av.mm-cg.com",
        "login": "https://18av.mm-cg.com/zh/",
        "hosts": ["https://18av.mm-cg.com"],
        "desc": "网页登录，登录后返回点「手动填CK」保存",
    },
]

ACTIONS = [
    ("login", "登录", "登录账号"),
    ("relogin", "重新登录", "清除旧状态后重新登录"),
    ("input", "手动填CK", "读取当前网页 cookie 或粘贴 Cookie 串保存"),
    ("copy", "复制CK", "弹窗显示当前站点 Cookie"),
    ("logout", "退出登录", "清除登录状态"),
]


def _favicon(home):
    return home.rstrip("/") + "/favicon.ico"


class Spider(BaseSpider):
    def __init__(self):
        try:
            BaseSpider.__init__(self)
        except Exception:
            pass

    def init(self, extend=""):
        self.ext = {}
        if isinstance(extend, dict):
            self.ext = extend
        elif isinstance(extend, str) and extend.strip().startswith("{"):
            try:
                self.ext = json.loads(extend)
            except Exception:
                self.ext = {}

    # ---------- 工具 ----------

    @staticmethod
    def _site(key):
        for s in SITES:
            if s.get("key") == key:
                return s
        return None

    def _cookie(self, url):
        net = getattr(self, "net", None)
        if net is None:
            return ""
        try:
            return str(net.getCookie(url) or "")
        except Exception:
            return ""

    def _set_cookie(self, url, name, value, max_age=None):
        net = getattr(self, "net", None)
        if net is None:
            return False
        line = "%s=%s; path=/" % (name, value)
        if max_age is not None:
            line += "; max-age=%d" % max_age
        try:
            net.setCookie(url, line)
            return True
        except Exception:
            return False

    def _hosts(self, s):
        return [s["home"]] + [h for h in s.get("hosts", []) if h != s["home"]]

    def _clear_cookies(self, s):
        for h in self._hosts(s):
            ck = self._cookie(h + "/")
            for kv in str(ck or "").split(";"):
                kv = kv.strip()
                if "=" in kv:
                    name = kv.split("=", 1)[0].strip()
                    if name:
                        self._set_cookie(h + "/", name, "", 0)

    def _is_logged(self, s):
        try:
            return bool(self.local.get("login_" + s["key"]))
        except Exception:
            return False

    def _mark_logged(self, s, flag):
        try:
            if flag:
                self.local.set("login_" + s["key"], "1")
            else:
                self.local.delete("login_" + s["key"])
        except Exception:
            pass

    def _logout(self, s):
        url = s.get("logout")
        if url:
            try:
                self.net.req(s["home"] + url, {
                    "cookie": True,
                    "headers": {"User-Agent": UA},
                    "timeout": 15000,
                })
            except Exception:
                pass
        self._clear_cookies(s)
        self._mark_logged(s, False)

    # ---------- 卡片 ----------

    def _site_card(self, s):
        return {
            "vod_id": "site:" + s["key"],
            "vod_name": s["name"],
            "vod_pic": s.get("icon") or _favicon(s["home"]),
            "vod_remarks": "已登录" if self._is_logged(s) else "未登录",
            "vod_content": s.get("desc", ""),
            "vod_tag": "folder",
            "style": {"type": "rect", "ratio": 1.0},
        }

    def _setting_card(self, s):
        return {
            "vod_id": "site:" + s["key"],
            "vod_name": s["name"] + " 设置",
            "vod_pic": s.get("icon") or _favicon(s["home"]),
            "vod_remarks": "已登录" if self._is_logged(s) else "未登录",
            "vod_tag": "folder",
            "style": {"type": "list"},
        }

    def _op_card(self, s, act, name, desc):
        return {
            "vod_id": "%s:%s" % (s["key"], act),
            "vod_name": name,
            "vod_pic": "",
            "vod_remarks": desc,
            "action": "%s:%s" % (act, s["key"]),
            "style": {"type": "list"},
        }

    # ---------- 入口 ----------

    def homeContent(self, filter=None):
        # list 留空：避免 App 自动加写死的「推荐」tab
        return {
            "class": [
                {"type_id": "all", "type_name": "总表"},
                {"type_id": "names", "type_name": "网站设置"},
            ],
            "filters": {},
            "list": [],
        }

    def homeVideoContent(self):
        return {"list": []}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        t = str(tid or "all")
        if t.startswith("site:"):
            s = self._site(t[5:])
            if s is None:
                lst = []
            else:
                lst = [self._op_card(s, a, n, d) for a, n, d in ACTIONS]
            return {"list": lst, "page": 1, "pagecount": 1,
                    "limit": len(lst), "total": len(lst)}
        if t == "names":
            lst = [self._setting_card(s) for s in SITES]
        else:
            lst = [self._site_card(s) for s in SITES]
        return {"list": lst, "page": 1, "pagecount": 1,
                "limit": len(lst), "total": len(lst)}

    def searchContent(self, key, quick=False, pg="1"):
        kw = str(key or "").strip().lower()
        if not kw:
            return {"list": []}
        return {"list": [self._site_card(s) for s in SITES
                         if kw in s["name"].lower() or kw in s["key"].lower()]}

    def detailContent(self, ids):
        raw = str(ids[0] if ids else "")
        sid = raw[5:] if raw.startswith("site:") else raw.split(":")[0]
        s = self._site(sid)
        if s is None:
            return {"list": []}
        logged = self._is_logged(s)
        ck = self._cookie(s["home"] + "/")
        lines = ["状态：" + ("已登录" if logged else "未登录"),
                 "Cookie 长度：%d" % len(ck)]
        return {"list": [{
            "vod_id": sid,
            "vod_name": s["name"],
            "vod_pic": s.get("icon") or _favicon(s["home"]),
            "vod_remarks": "已登录" if logged else "未登录",
            "vod_content": "\n".join(lines),
        }]}

    # ---------- 动作 ----------

    def _api_login(self, s):
        """MissAV：弹窗填邮箱密码 → POST 登录接口。"""
        try:
            result = self.dialog({
                "title": s["name"] + " 登录",
                "message": "输入注册邮箱和密码登录",
                "cancelable": True,
                "inputs": [
                    {"name": "email", "label": "邮箱", "type": "text", "required": True},
                    {"name": "password", "label": "密码", "type": "password", "required": True},
                ],
                "buttons": [{"id": "ok", "label": "登录"}],
            })
        except Exception as e:
            return {"msg": "弹窗失败：" + type(e).__name__}
        if not result or result.get("button") != "ok":
            return {}
        vals = result.get("values") or {}
        email = str(vals.get("email") or "").strip()
        password = str(vals.get("password") or "")
        if not email or not password:
            return {"msg": "请填写邮箱和密码"}
        self._clear_cookies(s)
        try:
            r = self.net.req(s["home"] + s["api_login"], {
                "method": "POST",
                "postType": "json",
                "data": {"email": email, "password": password, "remember": True},
                "cookie": True,
                "headers": {
                    "Accept": "application/json",
                    "User-Agent": UA,
                    "Origin": s["home"],
                    "Referer": s["login"],
                },
                "timeout": 20000,
            })
        except Exception as e:
            return {"msg": "请求失败：" + type(e).__name__}
        err = str((r or {}).get("error") or "")
        if err:
            return {"msg": "请求异常：" + err[:60]}
        content = (r or {}).get("content") or ""
        try:
            data = json.loads(content) if isinstance(content, str) else content
        except Exception:
            data = {}
        user = data.get("user") if isinstance(data, dict) else None
        if user and isinstance(user, dict):
            self._mark_logged(s, True)
            return {"msg": "登录成功"}
        code = str((r or {}).get("code") or "")
        return {"msg": "登录失败 HTTP %s" % (code or "?")}

    def _web_login(self, s):
        """其它站点：打开登录页，用户登录后返回，再用「手动填CK」保存。"""
        return {
            "web": {"url": s["login"], "mode": "view"},
            "msg": "登录完成后返回，点「手动填CK」保存",
        }

    def _do_input(self, s):
        """手动填CK：空着点确定就自动读取当前网页 cookie；也可粘贴 Cookie 串。"""
        try:
            result = self.dialog({
                "title": s["name"] + " 手动填CK",
                "message": "可直接点确定读取网页 Cookie；或粘贴 Cookie 串（name=value; ...）后确定",
                "cancelable": True,
                "inputs": [
                    {"name": "ck", "label": "Cookie（留空自动读取）", "type": "textarea"},
                ],
                "buttons": [{"id": "ok", "label": "保存"}],
            })
        except Exception as e:
            return {"msg": "弹窗失败：" + type(e).__name__}
        if not result or result.get("button") != "ok":
            return {}
        text = str((result.get("values") or {}).get("ck") or "").strip()
        if not text:
            ck = self._cookie(s["home"] + "/")
            if not ck:
                return {"msg": "当前网页没有 Cookie，请先登录"}
            self._mark_logged(s, True)
            return {"msg": "已读取当前 Cookie（%d 字节）" % len(ck)}
        pairs = {}
        for kv in re.split(r"[;\n]", text):
            kv = kv.strip()
            if "=" not in kv:
                continue
            k, _, v = kv.partition("=")
            k, v = k.strip(), v.strip()
            if k:
                pairs[k] = v
        if not pairs:
            return {"msg": "没有解析到 name=value"}
        for h in self._hosts(s):
            for k, v in pairs.items():
                self._set_cookie(h + "/", k, v)
        self._mark_logged(s, True)
        return {"msg": "已写入 %d 项 Cookie" % len(pairs)}

    def _do_copy(self, s):
        ck = self._cookie(s["home"] + "/")
        if not ck:
            return {"msg": "当前站点没有 Cookie"}
        try:
            self.dialog({
                "title": s["name"] + " Cookie",
                "message": ck,
                "copyable": True,
                "cancelable": True,
                "buttons": [{"id": "ok", "label": "确定"}],
            })
        except Exception:
            return {"msg": ck}
        return {}

    def action(self, action):
        a = str(action or "").strip()
        if ":" in a:
            act, _, key = a.partition(":")
        else:
            act, key = a, (SITES[0]["key"] if SITES else "")
        s = self._site(key)
        if s is None or not act:
            return {}
        if act in ("login", "relogin"):
            if act == "relogin":
                self._logout(s)
            if s.get("api_login"):
                return self._api_login(s)
            return self._web_login(s)
        if act == "input":
            return self._do_input(s)
        if act == "copy":
            return self._do_copy(s)
        if act == "logout":
            self._logout(s)
            return {"msg": "已退出登录：" + s["name"]}
        return {}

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
