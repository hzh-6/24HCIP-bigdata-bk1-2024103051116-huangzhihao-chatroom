/* 前端只负责渲染与轮询，所有读写都走后端服务层接口。 */
(function () {
  var list = document.getElementById('message-list');
  var tip = document.getElementById('send-tip');
  var contentInput = document.getElementById('content');
  var sendForm = document.getElementById('send-form');
  var onlineCount = document.getElementById('online-count');
  var onlineList = document.getElementById('online-list');
  var tabHot = document.getElementById('tab-hot');
  var tabHistory = document.getElementById('tab-history');
  var historyNav = document.getElementById('history-nav');
  var btnPrev = document.getElementById('btn-prev');
  var historyTip = document.getElementById('history-tip');
  var me = document.querySelector('.me strong').textContent.trim();
  // 每个标签页独立令牌：地址参数优先，其次该标签页的 sessionStorage。
  var token = new URLSearchParams(location.search).get('t') || sessionStorage.getItem('chat_token') || '';
  if (token) sessionStorage.setItem('chat_token', token);
  function apiFetch(path, opts) {
    opts = opts || {};
    opts.headers = opts.headers || {};
    if (token) opts.headers['X-Chat-Token'] = token;
    return fetch(path, opts);
  }
  var mode = 'hot';
  var cursor = 0;

  function fmtTime(s) { return s ? s.slice(5, 19) : ''; }

  // 同一浏览器配置下的多个窗口共享 Cookie：别的窗口重新登录后，
  // 本页顶部的昵称是旧静态文本，而请求已使用新令牌。以接口返回的身份为准同步。
  function syncIdentity(nickname) {
    if (!nickname || nickname === me) return;
    me = nickname;
    document.querySelector('.me strong').textContent = nickname;
    document.title = '聊天室 - ' + nickname;
    tip.style.color = '#c0392b';
    tip.textContent = '当前会话已切换为 ' + nickname + '，页面已自动同步';
    setTimeout(function () { tip.textContent = ''; }, 3000);
  }

  function renderMessages(items) {
    if (!items || !items.length) {
      list.innerHTML = '<div class="empty-tip">暂无消息</div>';
      return;
    }
    var html = '';
    // 热消息接口返回按时间从新到旧，翻转为从旧到新展示
    var ordered = mode === 'hot' ? items.slice().reverse() : items;
    ordered.forEach(function (m) {
      var mine = m.nickname === me;
      html += '<div class="msg' + (mine ? ' mine' : '') + '">' +
        '<div class="meta"><strong>' + escapeHtml(m.nickname) + '</strong> ' + fmtTime(m.sent_at) + '</div>' +
        '<div class="body">' + escapeHtml(m.content) + '</div></div>';
    });
    list.innerHTML = html;
    list.scrollTop = list.scrollHeight;
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function loadHot() {
    mode = 'hot';
    tabHot.classList.add('active');
    tabHistory.classList.remove('active');
    historyNav.hidden = true;
    apiFetch('/api/messages').then(function (r) { return r.json(); }).then(function (d) {
      if (!d.ok) return;
      syncIdentity(d.nickname);
      renderMessages(d.messages);
    });
  }

  function loadHistory(next) {
    mode = 'history';
    tabHistory.classList.add('active');
    tabHot.classList.remove('active');
    historyNav.hidden = false;
    cursor = next || 0;
    apiFetch('/api/history?cursor=' + cursor).then(function (r) { return r.json(); }).then(function (d) {
      if (!d.ok) { tip.textContent = d.error || '历史加载失败'; return; }
      syncIdentity(d.nickname);
      renderMessages(d.messages);
      cursor = d.next_cursor;
      btnPrev.disabled = !d.has_more;
      historyTip.textContent = d.has_more ? '' : '已经到最早一页';
      if (!d.has_more) btnPrev.textContent = '没有更早消息了';
    });
  }

  tabHot.addEventListener('click', loadHot);
  tabHistory.addEventListener('click', function () { loadHistory(0); });
  btnPrev.addEventListener('click', function () { if (cursor > 0) loadHistory(cursor); });

  sendForm.addEventListener('submit', function (e) {
    e.preventDefault();
    var text = contentInput.value.trim();
    if (!text) return;
    tip.textContent = '';
    apiFetch('/api/send', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: text })
    }).then(function (r) { return r.json().then(function (d) { return { status: r.status, data: d }; }); })
      .then(function (res) {
        if (res.data.ok) {
          syncIdentity(res.data.message.nickname);
          contentInput.value = '';
          tip.style.color = '#38a169';
          tip.textContent = '发送成功';
          setTimeout(function () { tip.textContent = ''; tip.style.color = '#c0392b'; }, 1500);
          if (mode === 'hot') loadHot();
        } else {
          tip.style.color = '#c0392b';
          tip.textContent = res.data.error || '发送失败';
          if (res.status === 401) setTimeout(function () { location.href = '/login'; }, 1200);
        }
      });
  });

  function loadOnline() {
    apiFetch('/api/online').then(function (r) { return r.json(); }).then(function (d) {
      if (!d.ok) return;
      onlineCount.textContent = d.count;
      onlineList.innerHTML = d.users.map(function (u) {
        return '<li><span class="dot"></span>' + escapeHtml(u) + '</li>';
      }).join('');
    });
  }

  loadHot();
  loadOnline();
  setInterval(function () { if (mode === 'hot') loadHot(); }, 2000);
  setInterval(loadOnline, 5000);
  window.addEventListener('focus', function () { if (mode === 'hot') loadHot(); });
  // 关闭/离开页面时挂起登出；sendBeacon 在页面卸载时仍能发出请求。
  window.addEventListener('pagehide', function () {
    if (navigator.sendBeacon) navigator.sendBeacon('/api/leave?t=' + encodeURIComponent(token));
  });
  var logoutBtn = document.getElementById('logout-btn');
  if (logoutBtn) logoutBtn.addEventListener('click', function (e) {
    e.preventDefault();
    apiFetch('/logout', { method: 'POST' }).then(function () {
      sessionStorage.removeItem('chat_token');
      location.href = '/login';
    });
  });
})();
