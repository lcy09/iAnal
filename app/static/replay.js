/* STATIC 回放专用的最小原生脚本：仅切换同目录静态 memo 文件，不发起任何网络请求。 */
(function () {
  'use strict';

  function initSnapshotReplay() {
    var app = document.getElementById('recorded-app');
    var frame = document.getElementById('recorded-frame');
    var btnZh = document.getElementById('rec-btn-zh');
    var btnEn = document.getElementById('rec-btn-en');
    if (!app || !frame || !btnZh || !btnEn) return;
    var base = String(app.getAttribute('data-memo-base') || 'memo').replace(/\/+$/, '');

    function memoPath(lang) {
      return base + '/' + (lang === 'en' ? 'en' : 'zh') + '.html';
    }

    function setLanguage(lang, focusFrame) {
      var target = lang === 'en' ? 'en' : 'zh';
      var src = memoPath(target);
      if (frame.getAttribute('src') !== src) frame.setAttribute('src', src);
      btnZh.classList.toggle('is-active', target === 'zh');
      btnEn.classList.toggle('is-active', target === 'en');
      btnZh.setAttribute('aria-pressed', String(target === 'zh'));
      btnEn.setAttribute('aria-pressed', String(target === 'en'));
      app.setAttribute('data-replay-lang', target);
      if (focusFrame && typeof frame.focus === 'function') frame.focus();
    }

    btnZh.addEventListener('click', function () { setLanguage('zh', false); });
    btnEn.addEventListener('click', function () { setLanguage('en', false); });
    setLanguage('zh', false);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initSnapshotReplay);
  } else {
    initSnapshotReplay();
  }
})();
