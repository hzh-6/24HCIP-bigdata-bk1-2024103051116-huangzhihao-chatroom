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
  var mode = 'hot';
  var cursor = 0;

  function fmtTime(s) { return s ? s.slice(5, 19) : ''; }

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
    fetch('/api/messages').then(function (r) { return r.json(); }).then(function (d) {
      if (d.ok) renderMessages(d.messages);
    });
  }

  function loadHistory(next) {
    mode = 'history';
    tabHistory.classList.add('active');
    tabHot.classList.remove('active');
    historyNav.hidden = false;
    cursor = next || 0;
    fetch('/api/history?cursor=' + cursor).then(function (r) { return r.json(); }).then(function (d) {
      if (!d.ok) { tip.textContent = d.error || '历史加载失败'; return; }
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
    fetch('/api/send', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: text })
    }).then(function (r) { return r.json().then(function (d) { return { status: r.status, data: d }; }); })
      .then(function (res) {
        if (res.data.ok) {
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
    fetch('/api/online').then(function (r) { return r.json(); }).then(function (d) {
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
})();
