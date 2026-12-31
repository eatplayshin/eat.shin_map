/* eat.shin_map — 지도 홈페이지 스크립트
 * 모든 데이터는 상대경로(./data/*.json)로 불러옵니다.
 */
(function () {
  'use strict';

  var DATA_URLS = {
    posts: './data/posts.json',
    unmatched: './data/unmatched.json',
    overrides: './data/overrides.json',
    meta: './data/meta.json'
  };

  var KOREA_CENTER = [36.3, 127.9];
  var KOREA_ZOOM = 7;
  var PIN_ICON_URL = 'https://unpkg.com/leaflet@1.9.4/dist/images/';

  /* ---------------- 순수 도우미 함수 (테스트 가능) ---------------- */

  function normKey(value) {
    return String(value == null ? '' : value).replace(/\s+/g, ' ').trim().toLowerCase();
  }

  function isValidCoord(lat, lng) {
    if (lat === '' || lng === '' || lat == null || lng == null) return false;
    var la = Number(lat);
    var lo = Number(lng);
    if (!isFinite(la) || !isFinite(lo)) return false;
    if (Math.abs(la) > 90 || Math.abs(lo) > 180) return false;
    if (la === 0 && lo === 0) return false;
    return true;
  }

  function buildOverrideIndex(overrides) {
    var index = { exact: {}, norm: {} };
    if (!overrides || typeof overrides !== 'object' || Array.isArray(overrides)) return index;
    Object.keys(overrides).forEach(function (key) {
      var val = overrides[key];
      if (!val || typeof val !== 'object') return;
      if (!isValidCoord(val.lat, val.lng)) return;
      var label = typeof val.label === 'string' ? val.label.trim() : '';
      var entry = {
        lat: Number(val.lat),
        lng: Number(val.lng),
        label: label || null,
        key: key
      };
      index.exact[key] = entry;
      index.norm[normKey(key)] = entry;
    });
    return index;
  }

  function findOverride(index, post) {
    if (!index || !post) return null;
    var candidates = [post.permalink, post.id, post.place];
    var i;
    for (i = 0; i < candidates.length; i++) {
      var c = candidates[i];
      if (!c) continue;
      if (index.exact[c]) return index.exact[c];
      var n = index.norm[normKey(c)];
      if (n) return n;
    }
    return null;
  }

  function resolvePostCoords(post, overrideIndex) {
    if (!post) return null;
    var ov = findOverride(overrideIndex, post);
    if (ov) {
      return {
        lat: ov.lat,
        lng: ov.lng,
        label: ov.label || post.place || post.label || ''
      };
    }
    if (isValidCoord(post.lat, post.lng)) {
      return {
        lat: Number(post.lat),
        lng: Number(post.lng),
        label: post.label || post.place || ''
      };
    }
    return null;
  }

  function normalizePosts(raw) {
    if (Array.isArray(raw)) return raw;
    if (raw && Array.isArray(raw.posts)) return raw.posts;
    return [];
  }

  function normalizeUnmatched(raw) {
    if (Array.isArray(raw)) return raw;
    if (raw && Array.isArray(raw.items)) return raw.items;
    if (raw && Array.isArray(raw.unmatched)) return raw.unmatched;
    return [];
  }

  function yearOf(post) {
    if (!post) return '';
    if (post.date) return String(post.date).slice(0, 4);
    if (post.timestamp) {
      var d = new Date(post.timestamp);
      if (!isNaN(d.getTime())) return String(d.getFullYear());
    }
    return '';
  }

  function formatDate(post) {
    var raw = post && post.date ? String(post.date) : '';
    if (!raw && post && post.timestamp) raw = String(post.timestamp).slice(0, 10);
    if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
      return raw.replace(/-/g, '.');
    }
    return raw || '날짜 없음';
  }

  function buildHaystack(post) {
    var parts = [
      post && post.place,
      post && post.label,
      post && post.summary,
      post && post.caption,
      post && post.date
    ];
    var out = [];
    for (var i = 0; i < parts.length; i++) {
      if (parts[i]) out.push(String(parts[i]));
    }
    return out.join(' ').toLowerCase();
  }

  function filterPosts(posts, options) {
    var opts = options || {};
    var year = opts.year ? String(opts.year) : '';
    var tokens = String(opts.query || '').toLowerCase().split(/\s+/).filter(function (t) { return t.length > 0; });
    return (posts || []).filter(function (post) {
      if (!post || typeof post !== 'object') return false;
      if (year && yearOf(post) !== year) return false;
      if (tokens.length) {
        var hay = buildHaystack(post);
        for (var i = 0; i < tokens.length; i++) {
          if (hay.indexOf(tokens[i]) === -1) return false;
        }
      }
      return true;
    });
  }

  function collectYears(posts) {
    var seen = {};
    var years = [];
    (posts || []).forEach(function (p) {
      var y = yearOf(p);
      if (y && !seen[y]) {
        seen[y] = true;
        years.push(y);
      }
    });
    years.sort(function (a, b) { return b.localeCompare(a); });
    return years;
  }

  function summarizePost(post) {
    if (!post) return '';
    if (post.summary) return String(post.summary);
    var caption = String(post.caption || '');
    var lines = caption.split(/\r?\n/);
    var kept = [];
    lines.forEach(function (line) {
      var s = line.trim();
      if (!s) return;
      if (s.indexOf('📍') !== -1) return;
      var words = s.split(/\s+/).filter(function (w) { return w.charAt(0) !== '#'; });
      if (words.length) kept.push(words.join(' '));
    });
    var text = kept.join(' ').replace(/\s+/g, ' ').trim();
    if (text.length > 140) text = text.slice(0, 139).replace(/\s+$/, '') + '…';
    return text;
  }

  function formatSyncedAt(value) {
    if (!value) return '';
    var d = new Date(value);
    if (isNaN(d.getTime())) return String(value);
    try {
      return new Intl.DateTimeFormat('ko-KR', {
        timeZone: 'Asia/Seoul',
        year: 'numeric',
        month: 'numeric',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false
      }).format(d);
    } catch (err) {
      return String(value);
    }
  }

  /* ---------------- 데이터 불러오기 ---------------- */

  function loadJson(url, fallback) {
    return fetch(url, { cache: 'no-cache' })
      .then(function (res) {
        if (!res.ok) return fallback;
        return res.json().then(function (data) { return data; }, function () { return fallback; });
      })
      .catch(function () { return fallback; });
  }

  /* ---------------- 화면 그리기 ---------------- */

  function createPopupElement(post, display) {
    var wrap = document.createElement('div');
    wrap.className = 'post-popup';

    var thumbWrap = document.createElement('div');
    thumbWrap.className = 'popup-thumb-wrap';
    wrap.appendChild(thumbWrap);

    function showFallback() {
      thumbWrap.textContent = '';
      var fb = document.createElement('div');
      fb.className = 'popup-thumb-fallback';
      fb.setAttribute('aria-hidden', 'true');
      fb.textContent = '📍';
      thumbWrap.appendChild(fb);
    }

    if (post.thumbnail) {
      var img = document.createElement('img');
      img.className = 'popup-thumb';
      img.alt = display.label || '게시글 사진';
      img.loading = 'lazy';
      img.decoding = 'async';
      img.referrerPolicy = 'no-referrer';
      img.onerror = showFallback;
      img.src = post.thumbnail;
      thumbWrap.appendChild(img);
    } else {
      showFallback();
    }

    var body = document.createElement('div');
    body.className = 'popup-body';
    wrap.appendChild(body);

    var title = document.createElement('p');
    title.className = 'popup-place';
    title.textContent = display.label || '장소 이름 없음';
    body.appendChild(title);

    var date = document.createElement('p');
    date.className = 'popup-date';
    date.textContent = formatDate(post);
    body.appendChild(date);

    var summaryText = summarizePost(post);
    if (summaryText) {
      var summary = document.createElement('p');
      summary.className = 'popup-summary';
      summary.textContent = summaryText;
      body.appendChild(summary);
    }

    if (post.permalink) {
      var link = document.createElement('a');
      link.className = 'popup-link';
      link.href = post.permalink;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = '인스타그램에서 보기';
      body.appendChild(link);
    } else {
      var nolink = document.createElement('p');
      nolink.className = 'popup-nolink';
      nolink.textContent = '인스타그램 링크는 아직 없어요';
      body.appendChild(nolink);
    }

    return wrap;
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      try {
        var ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        document.body.appendChild(ta);
        ta.select();
        var ok = document.execCommand('copy');
        document.body.removeChild(ta);
        if (ok) resolve(); else reject(new Error('copy failed'));
      } catch (err) {
        reject(err);
      }
    });
  }

  function bindCopyButton(button, text) {
    button.addEventListener('click', function () {
      copyText(text).then(function () {
        button.textContent = '복사됨!';
        setTimeout(function () { button.textContent = '키 복사'; }, 1600);
      }, function () {
        button.textContent = '복사 실패';
        setTimeout(function () { button.textContent = '키 복사'; }, 1600);
      });
    });
  }

  function createUnmatchedItem(item, overrideIndex) {
    var li = document.createElement('li');
    li.className = 'unmatched-item';

    var head = document.createElement('div');
    head.className = 'unmatched-item-head';
    li.appendChild(head);

    var place = document.createElement('span');
    place.className = 'um-place';
    if (item.place) {
      place.textContent = item.place;
    } else {
      place.className = 'um-place is-missing';
      place.textContent = '📍 태그 없음';
    }
    head.appendChild(place);

    var date = document.createElement('span');
    date.className = 'um-date';
    date.textContent = formatDate(item);
    head.appendChild(date);

    var isNoTag = !item.place;
    var chip = document.createElement('span');
    chip.className = 'um-chip';
    chip.textContent = isNoTag ? '장소 태그 없음' : '좌표 변환 실패';
    head.appendChild(chip);

    var ov = findOverride(overrideIndex, item);
    if (ov) {
      var okChip = document.createElement('span');
      okChip.className = 'um-chip is-ok';
      okChip.textContent = '보정 좌표 있음 · 다음 동기화에 반영';
      head.appendChild(okChip);
    }

    var summaryText = summarizePost(item);
    if (summaryText) {
      var summary = document.createElement('p');
      summary.className = 'um-summary';
      summary.textContent = summaryText;
      li.appendChild(summary);
    }

    var actions = document.createElement('div');
    actions.className = 'um-actions';
    li.appendChild(actions);

    if (item.permalink) {
      var link = document.createElement('a');
      link.className = 'um-link';
      link.href = item.permalink;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = '인스타그램에서 보기';
      actions.appendChild(link);
    }

    var copyKey = item.place || item.permalink || item.id || '';
    if (copyKey) {
      var copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'um-copy';
      copyBtn.textContent = '키 복사';
      copyBtn.title = 'overrides.json 키로 쓸 값을 복사';
      bindCopyButton(copyBtn, copyKey);
      actions.appendChild(copyBtn);
    }

    if (!ov) {
      var fix = document.createElement('div');
      fix.className = 'um-fix';
      if (isNoTag) {
        fix.appendChild(document.createTextNode('해결: 인스타 캡션 끝에 '));
        var code1 = document.createElement('code');
        code1.textContent = '📍 장소명';
        fix.appendChild(code1);
        fix.appendChild(document.createTextNode(' 한 줄을 추가하거나, overrides.json에 permalink를 키로 좌표를 적어 주세요.'));
      } else {
        fix.appendChild(document.createTextNode('해결: overrides.json에 '));
        var code2 = document.createElement('code');
        code2.textContent = '"' + item.place + '": { "lat": ?, "lng": ? }';
        fix.appendChild(code2);
        fix.appendChild(document.createTextNode(' 를 추가하세요.'));
      }
      actions.appendChild(fix);
    }

    return li;
  }

  /* ---------------- 앱 초기화 ---------------- */

  function init() {
    var els = {
      map: document.getElementById('map'),
      yearFilter: document.getElementById('yearFilter'),
      searchInput: document.getElementById('searchInput'),
      countBadge: document.getElementById('countBadge'),
      emptyState: document.getElementById('emptyState'),
      emptyTitle: document.getElementById('emptyTitle'),
      emptyDesc: document.getElementById('emptyDesc'),
      filterEmpty: document.getElementById('filterEmpty'),
      clearFilterBtn: document.getElementById('clearFilterBtn'),
      unmatchedPanel: document.getElementById('unmatchedPanel'),
      unmatchedToggle: document.getElementById('unmatchedToggle'),
      unmatchedBody: document.getElementById('unmatchedBody'),
      unmatchedCount: document.getElementById('unmatchedCount'),
      unmatchedList: document.getElementById('unmatchedList'),
      metaInfo: document.getElementById('metaInfo')
    };

    if (!els.map || typeof L === 'undefined') {
      if (els.metaInfo) els.metaInfo.textContent = '지도 라이브러리를 불러오지 못했어요.';
      return;
    }

    if (L.Icon && L.Icon.Default) {
      L.Icon.Default.imagePath = PIN_ICON_URL;
    }

    var pinIcon = L.divIcon({
      className: 'eat-pin-wrap',
      html: '<div class="eat-pin"></div>',
      iconSize: [30, 34],
      iconAnchor: [15, 30],
      popupAnchor: [0, -28]
    });

    var map = L.map(els.map, {
      zoomControl: true,
      attributionControl: false,
      minZoom: 2
    });
    map.setView(KOREA_CENTER, KOREA_ZOOM);

    L.control.attribution({ position: 'topright', prefix: false }).addTo(map);

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>'
    }).addTo(map);

    var clusterGroup = L.markerClusterGroup({
      showCoverageOnHover: false,
      maxClusterRadius: 50,
      spiderfyOnMaxZoom: true,
      chunkedLoading: true
    });
    map.addLayer(clusterGroup);

    var state = {
      allPosts: [],
      locatedPosts: [],
      unmatched: [],
      overrideIndex: buildOverrideIndex({}),
      meta: {},
      filtered: [],
      didInitialFit: false
    };

    function updateCount(shown) {
      var total = state.locatedPosts.length;
      if (shown === total) {
        els.countBadge.textContent = total + '곳';
      } else {
        els.countBadge.textContent = shown + ' / ' + total + '곳';
      }
      els.countBadge.title = '지도에 표시되는 장소 ' + shown + '곳 (좌표가 있는 게시글 전체 ' + total + '곳)';
    }

    function renderMarkers(fitView) {
      clusterGroup.clearLayers();
      var filtered = filterPosts(state.locatedPosts, {
        year: els.yearFilter.value,
        query: els.searchInput.value
      });
      state.filtered = filtered;

      var markers = [];
      filtered.forEach(function (post) {
        var display = resolvePostCoords(post, state.overrideIndex);
        if (!display) return;
        var marker = L.marker([display.lat, display.lng], { icon: pinIcon, keyboard: true });
        marker.bindPopup(createPopupElement(post, display), {
          maxWidth: 260,
          minWidth: 220,
          autoPanPadding: [20, 20]
        });
        markers.push(marker);
      });

      if (markers.length) {
        clusterGroup.addLayers(markers);
      }

      updateCount(markers.length);

      var hasFilter = Boolean(els.yearFilter.value || els.searchInput.value.trim());
      els.filterEmpty.hidden = !(state.locatedPosts.length > 0 && markers.length === 0 && hasFilter);

      if (markers.length && (fitView || !state.didInitialFit)) {
        state.didInitialFit = true;
        var bounds = clusterGroup.getBounds();
        if (bounds && bounds.isValid()) {
          map.fitBounds(bounds, { padding: [34, 34], maxZoom: 13 });
        }
      }
    }

    function renderEmptyState() {
      var hasAnyPost = state.allPosts.length > 0;
      var hasLocated = state.locatedPosts.length > 0;
      if (hasLocated) {
        els.emptyState.hidden = true;
        return;
      }
      els.emptyState.hidden = false;
      if (!hasAnyPost) {
        els.emptyTitle.textContent = '아직 연동된 게시글이 없습니다.';
        els.emptyDesc.innerHTML = 'README 안내에 따라 Instagram 토큰을 연결하면<br>인스타그램 게시글이 이 지도에 자동으로 표시됩니다.';
      } else {
        els.emptyTitle.textContent = '아직 지도에 표시할 장소가 없어요.';
        els.emptyDesc.innerHTML = '게시글은 있지만 좌표를 찾지 못했어요.<br>아래 <b>미분류 목록</b>을 확인해 주세요.';
      }
    }

    function renderYears() {
      var years = collectYears(state.locatedPosts);
      var current = els.yearFilter.value;
      els.yearFilter.innerHTML = '';
      var allOpt = document.createElement('option');
      allOpt.value = '';
      allOpt.textContent = '전체 연도';
      els.yearFilter.appendChild(allOpt);
      years.forEach(function (y) {
        var opt = document.createElement('option');
        opt.value = y;
        opt.textContent = y + '년';
        els.yearFilter.appendChild(opt);
      });
      if (current && years.indexOf(current) !== -1) {
        els.yearFilter.value = current;
      }
    }

    function renderUnmatched() {
      var items = state.unmatched;
      els.unmatchedList.innerHTML = '';
      if (!items.length) {
        els.unmatchedPanel.hidden = true;
        return;
      }
      els.unmatchedPanel.hidden = false;
      els.unmatchedCount.textContent = String(items.length);
      items.forEach(function (item) {
        if (!item || typeof item !== 'object') return;
        els.unmatchedList.appendChild(createUnmatchedItem(item, state.overrideIndex));
      });
    }

    function renderMeta() {
      var meta = state.meta || {};
      var parts = [];
      if (meta.last_synced_at) {
        parts.push('마지막 업데이트 ' + formatSyncedAt(meta.last_synced_at));
      }
      if (typeof meta.total_posts === 'number') {
        parts.push('게시글 ' + meta.total_posts + '개');
      } else if (state.allPosts.length) {
        parts.push('게시글 ' + state.allPosts.length + '개');
      }
      if (!parts.length) {
        els.metaInfo.textContent = '아직 동기화 기록이 없어요';
      } else {
        els.metaInfo.textContent = parts.join(' · ');
      }
      els.metaInfo.title = els.metaInfo.textContent;
    }

    var searchTimer = null;
    els.searchInput.addEventListener('input', function () {
      if (searchTimer) clearTimeout(searchTimer);
      searchTimer = setTimeout(function () {
        renderMarkers(true);
      }, 160);
    });

    els.yearFilter.addEventListener('change', function () {
      renderMarkers(true);
    });

    els.clearFilterBtn.addEventListener('click', function () {
      els.searchInput.value = '';
      els.yearFilter.value = '';
      renderMarkers(true);
    });

    els.unmatchedToggle.addEventListener('click', function () {
      var panel = els.unmatchedPanel;
      var isOpen = panel.classList.toggle('is-open');
      els.unmatchedBody.hidden = !isOpen;
      els.unmatchedToggle.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
    });

    Promise.all([
      loadJson(DATA_URLS.posts, []),
      loadJson(DATA_URLS.unmatched, []),
      loadJson(DATA_URLS.overrides, {}),
      loadJson(DATA_URLS.meta, {})
    ]).then(function (results) {
      state.allPosts = normalizePosts(results[0]).filter(function (p) { return p && typeof p === 'object'; });
      state.unmatched = normalizeUnmatched(results[1]).filter(function (p) { return p && typeof p === 'object'; });
      state.overrideIndex = buildOverrideIndex(results[2]);
      state.meta = results[3] && typeof results[3] === 'object' ? results[3] : {};

      state.locatedPosts = state.allPosts.filter(function (post) {
        return resolvePostCoords(post, state.overrideIndex) !== null;
      });

      renderYears();
      renderUnmatched();
      renderMeta();
      renderEmptyState();
      renderMarkers(false);
    });
  }

  /* ---------------- 내보내기 (테스트용) ---------------- */

  var testHooks = {
    normKey: normKey,
    isValidCoord: isValidCoord,
    buildOverrideIndex: buildOverrideIndex,
    findOverride: findOverride,
    resolvePostCoords: resolvePostCoords,
    normalizePosts: normalizePosts,
    normalizeUnmatched: normalizeUnmatched,
    yearOf: yearOf,
    formatDate: formatDate,
    filterPosts: filterPosts,
    collectYears: collectYears,
    summarizePost: summarizePost,
    formatSyncedAt: formatSyncedAt
  };

  if (typeof window !== 'undefined') {
    window.__eatShinMap = testHooks;
    if (typeof document !== 'undefined' && document.addEventListener) {
      if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
      } else {
        init();
      }
    }
  }
})();
