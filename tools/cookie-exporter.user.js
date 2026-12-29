// ==UserScript==
// @name         影视源 Cookie 导出
// @namespace    https://github.com/tetumeme/oktv
// @version      1.0
// @description  导出当前站点 Cookie（含 HttpOnly），显示键名、值长度和完整串，一键复制，用于 ok影视/FongMi 登录管理
// @match        *://*/*
// @grant        GM_cookie
// @grant        GM_setClipboard
// @grant        GM_registerMenuCommand
// @run-at       document-idle
// ==/UserScript==

(function () {
  'use strict';

  function fmt(list) {
    return list.map(function (c) {
      return c.name + '(' + (c.value || '').length + ')';
    }).join(' | ');
  }

  function full(list) {
    return list.map(function (c) {
      return c.name + '=' + c.value;
    }).join('; ');
  }

  function pick() {
    var out = [];
    try {
      out = GM_cookie.list({ url: location.href }) || [];
    } catch (e) { /* 旧版 TM 无 GM_cookie */ }
    // document.cookie 兜底（拿不到 HttpOnly，但 GM_cookie 不可用时至少有东西）
    document.cookie.split(';').forEach(function (kv) {
      kv = kv.trim();
      if (!kv) return;
      var i = kv.indexOf('=');
      var n = kv.slice(0, i), v = kv.slice(i + 1);
      if (!out.some(function (c) { return c.name === n; })) out.push({ name: n, value: v });
    });
    return out;
  }

  function show() {
    var list = pick();
    if (!list.length) return alert('当前站点没有 Cookie');
    var host = location.host;
    var box = document.createElement('div');
    box.style.cssText = 'position:fixed;z-index:999999;left:50%;top:50%;transform:translate(-50%,-50%);' +
      'max-width:520px;width:92vw;background:#1e1e1e;color:#eee;border:1px solid #555;border-radius:10px;' +
      'padding:14px 16px;font:13px/1.5 monospace;box-shadow:0 8px 32px rgba(0,0,0,.6)';
    box.innerHTML =
      '<div style="font-weight:bold;margin-bottom:8px">Cookie · ' + host + '</div>' +
      '<div style="color:#9fd;margin-bottom:8px">' + fmt(list) + '</div>' +
      '<textarea readonly style="width:100%;height:120px;background:#111;color:#ddd;border:1px solid #444;' +
      'border-radius:6px;padding:8px;box-sizing:border-box;word-break:break-all">' +
      full(list).replace(/</g, '&lt;') + '</textarea>' +
      '<div style="text-align:right;margin-top:10px">' +
      '<button id="__ck_copy" style="padding:5px 14px;border:0;border-radius:6px;background:#2d7d46;color:#fff;cursor:pointer">复制</button> ' +
      '<button id="__ck_close" style="padding:5px 14px;border:0;border-radius:6px;background:#444;color:#fff;cursor:pointer;margin-left:6px">关闭</button></div>';
    document.body.appendChild(box);
    box.querySelector('#__ck_copy').onclick = function () {
      var text = full(list);
      if (typeof GM_setClipboard === 'function') GM_setClipboard(text);
      else navigator.clipboard.writeText(text);
      this.textContent = '已复制'; this.disabled = true;
    };
    box.querySelector('#__ck_close').onclick = function () { box.remove(); };
  }

  GM_registerMenuCommand('导出当前站点 Cookie', show);
})();
