/* Shows one camera in an <img>. The platform only gives the browser the camera's address; it never relays video.
 *
 *   gspCam.watch(imgElement, 'CAM-ACC-0012', csrfToken, { onStop: fn, onMessage: fn }) -> Promise<controller>
 *   controller.stop()
 *
 * "mjpeg" cameras are shown as a live stream; "snapshot" cameras are re-fetched every 2 seconds.
 * Viewing stops by itself after the server's limit (5 minutes) so streams are never left open by accident.
 */
(function () {
  'use strict';
  function watch(img, code, csrf, opts) {
    opts = opts || {};
    var say = opts.onMessage || function () {};
    return fetch('/api/camera-registry/' + encodeURIComponent(code) + '/watch/', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'Accept': 'application/json', 'X-CSRFToken': csrf },
      body: '{}'
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (b) { return { ok: r.ok, body: b }; });
    }).then(function (res) {
      if (!res.ok) { say((res.body && res.body.detail) || 'Could not open this camera.'); return null; }
      var url = res.body.url, timer = null, killer = null, waiter = null, stopped = false, gotPicture = false;
      var snapUrl = /\/stream(\?.*)?$/.test(url) ? url.replace(/\/stream(\?.*)?$/, '/snapshot.jpg') : null;
      var usingSnaps = false;
      img.referrerPolicy = 'no-referrer';
      var corsRetried = false;
      img.crossOrigin = 'anonymous';   // lets the page save pictures/recordings if the camera program allows it
      function frame(u) { img.src = u + (u.indexOf('?') < 0 ? '?' : '&') + '_=' + Date.now(); }
      // Some browsers/networks refuse a continuous stream but still show still pictures, so fall back to those.
      function toSnapshots(why) {
        if (stopped || usingSnaps || !snapUrl) return false;
        usingSnaps = true;
        say('Live stream not available (' + why + '); showing a picture that refreshes every second instead…');
        frame(snapUrl);
        timer = setInterval(function () { frame(snapUrl); }, 1000);
        return true;
      }
      img.onerror = function () {
        if (stopped) return;
        if (!gotPicture && !corsRetried) {      // this camera does not send CORS headers: show it anyway, just not saveable
          corsRetried = true; img.removeAttribute('crossorigin');
          if (!usingSnaps && res.body.mode !== 'snapshot') img.src = url;
          return;
        }
        if (!usingSnaps && toSnapshots('the browser could not open it')) return;
        say('The camera did not answer at ' + (usingSnaps ? snapUrl : url) + '. The camera program is probably not running on this computer: start it with --serve 8081, then press Watch live again.');
      };
      img.onload = function () {
        gotPicture = true;
        if (waiter) { clearTimeout(waiter); waiter = null; }
        if (!stopped) say(usingSnaps ? 'Showing still pictures refreshed every second.' : '');
      };
      if (res.body.mode === 'snapshot') { frame(url); timer = setInterval(function () { frame(url); }, 2000); } else { img.src = url; }
      function stop() {
        if (stopped) return;
        stopped = true;
        if (timer) clearInterval(timer);
        if (killer) clearTimeout(killer);
        if (waiter) clearTimeout(waiter);
        img.removeAttribute('src');          // drops the connection to the camera
        if (opts.onStop) opts.onStop();
      }
      killer = setTimeout(stop, (res.body.max_seconds || 300) * 1000);
      say('Connecting to the camera…');
      waiter = setTimeout(function () {
        if (stopped || gotPicture) return;
        if (!toSnapshots('no live picture after 4 seconds')) {
          say('No picture from ' + url + '. Open that address in a new tab; if it also shows nothing, the camera program is not running (start it with --serve 8081).');
          return;
        }
        waiter = setTimeout(function () {
          if (!stopped && !gotPicture) say('No picture from ' + snapUrl + ' either. Open it in a new tab; if that shows nothing, the camera program is not running (start it with --serve 8081 and keep its window open).');
        }, 5000);
      }, 4000);
      document.addEventListener('visibilitychange', function hide() {
        if (document.hidden) { stop(); document.removeEventListener('visibilitychange', hide); }
      });
      return { stop: stop, name: res.body.name, url: url, canCapture: function () { return !corsRetried; } };
    });
  }

  // ---- full screen, snapshot, recording: shared by the dashboard viewer and the camera wall ----
  // tools(viewElement, getSource, { name, code, csrf, say, canCapture }) -> { show(on), stop() }
  // getSource() returns the <img> or <video> currently showing the picture. Files are saved to the operator's own
  // computer by the browser; the platform only records in the audit trail THAT a capture was made.
  function tools(view, getSource, o) {
    o = o || {};
    var say = o.say || function () {};
    var bar = document.createElement('div');
    bar.style.cssText = 'position:absolute;top:6px;right:6px;display:none;gap:6px;z-index:3';
    function mk(label, title) {
      var b = document.createElement('button'); b.type = 'button'; b.textContent = label; b.title = title;
      b.style.cssText = 'background:rgba(0,0,0,.65);color:#fff;border:1px solid rgba(255,255,255,.35);border-radius:6px;padding:4px 8px;cursor:pointer;font:12px system-ui,sans-serif;font-weight:600';
      bar.appendChild(b); return b;
    }
    var bFull = mk('⛶ Full screen', 'Fill the screen (Esc to leave)'), bSnap = mk('📸 Snapshot', 'Save the current picture'), bRec = mk('⏺ Record', 'Record until you press stop (max 5 minutes)');
    view.style.position = view.style.position || 'relative';
    view.appendChild(bar);
    var rec = null, timer = null, stopTimer = null, chunks = [];

    function log(kind) {
      if (!o.code || !o.csrf) return;
      try { fetch('/api/camera-registry/' + encodeURIComponent(o.code) + '/capture/', { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': o.csrf }, body: JSON.stringify({ kind: kind }) }); } catch (e) {}
    }
    function stamp() { var d = new Date(); return (o.name || 'camera') + '  ' + d.toLocaleString() + '  Ghana Security Platform (demo)'; }
    function size(src) { return src.videoWidth ? [src.videoWidth, src.videoHeight] : [src.naturalWidth, src.naturalHeight]; }
    function paint(ctx, src, w, h) {
      ctx.drawImage(src, 0, 0, w, h);
      ctx.fillStyle = 'rgba(0,0,0,.55)'; ctx.fillRect(0, h - 22, w, 22);
      ctx.fillStyle = '#fff'; ctx.font = '13px sans-serif'; ctx.fillText(stamp(), 8, h - 7);
    }
    function fileName(ext) { return (o.code || 'camera').replace(/[^A-Za-z0-9_-]/g, '') + '-' + new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19) + '.' + ext; }
    function save(blob, name) { var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(a.href); }, 5000); }
    function ready() {
      var src = getSource(); if (!src) { say('Nothing is playing yet.'); return null; }
      var sz = size(src); if (!sz[0]) { say('No picture yet to capture. Wait for the picture to appear.'); return null; }
      if (o.canCapture && !o.canCapture()) { say('This camera program does not allow saving pictures. Restart the detector from this version (it adds the needed permission).'); return null; }
      var c = document.createElement('canvas'); c.width = sz[0]; c.height = sz[1];
      var ctx = c.getContext('2d');
      try { paint(ctx, src, c.width, c.height); ctx.getImageData(0, 0, 1, 1); } catch (e) { say('This camera program does not allow saving pictures. Restart the detector from this version (it adds the needed permission).'); return null; }
      return { src: src, c: c, ctx: ctx };
    }
    bFull.addEventListener('click', function () {
      if (document.fullscreenElement) { document.exitFullscreen(); }
      else if (view.requestFullscreen) { view.requestFullscreen().catch(function () { say('The browser refused full screen.'); }); }
      else { say('This browser cannot do full screen here.'); }
    });
    bSnap.addEventListener('click', function () {
      var r = ready(); if (!r) return;
      r.c.toBlob(function (b) { if (b) { save(b, fileName('png')); log('snapshot'); say('Snapshot saved to your Downloads folder.'); } }, 'image/png');
    });
    function stopRec() {
      if (timer) { clearInterval(timer); timer = null; }
      if (stopTimer) { clearTimeout(stopTimer); stopTimer = null; }
      if (rec && rec.state !== 'inactive') rec.stop();
      rec = null; bRec.textContent = '⏺ Record'; bRec.style.background = 'rgba(0,0,0,.65)';
    }
    bRec.addEventListener('click', function () {
      if (rec) { stopRec(); return; }
      if (!window.MediaRecorder) { say('This browser cannot record video.'); return; }
      var r = ready(); if (!r) return;
      var stream = r.c.captureStream(10), mime = ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'].filter(function (m) { return MediaRecorder.isTypeSupported(m); })[0];
      chunks = [];
      var mr = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      mr.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
      mr.onstop = function () { if (chunks.length) { save(new Blob(chunks, { type: 'video/webm' }), fileName('webm')); log('recording'); say('Recording saved to your Downloads folder.'); } };
      mr.start(1000); rec = mr;
      timer = setInterval(function () { try { paint(r.ctx, getSource(), r.c.width, r.c.height); } catch (e) {} }, 100);
      stopTimer = setTimeout(stopRec, 5 * 60 * 1000);
      bRec.textContent = '⏹ Stop recording'; bRec.style.background = '#c0392b';
      say('Recording…');
    });
    return {
      show: function (on) { bar.style.display = on ? 'flex' : 'none'; },
      stop: function () { stopRec(); bar.style.display = 'none'; }
    };
  }
  window.gspCam = { watch: watch, tools: tools };
})();
