// First-party tag for the attrib collector, for sites without server-side GTM.
// <script src="/attrib.js" data-collector="https://collect.example.com" data-key="pk_web_..."></script>
// attrib.track('purchase', { ecommerce: { value: 49.9, currency: 'EUR', transaction_id: 'T1' } })
(function () {
  var script = document.currentScript;
  var URL_ = script.getAttribute('data-collector') + '/v1/events?k=' + encodeURIComponent(script.getAttribute('data-key'));
  var SESSION_MS = 30 * 60 * 1000;
  var consent = { analytics_storage: 'denied', ad_storage: 'denied', ad_user_data: 'denied', ad_personalization: 'denied' };

  function cookie(name, value, days) {
    if (value === undefined) {
      var m = document.cookie.match('(?:^|; )' + name + '=([^;]*)');
      return m ? decodeURIComponent(m[1]) : null;
    }
    document.cookie = name + '=' + encodeURIComponent(value) + '; max-age=' + days * 86400 + '; path=/; SameSite=Lax; Secure';
  }
  function uuid() {
    return crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2);
  }
  function clientId() {
    var id = cookie('_attrib_id');
    if (!id) { id = Math.floor(Math.random() * 1e10) + '.' + Math.floor(Date.now() / 1000); }
    if (consent.analytics_storage === 'granted') cookie('_attrib_id', id, 400);
    return id;
  }
  function sessionId() {
    var now = Date.now();
    var s = (cookie('_attrib_s') || '').split('.');
    var id = s[0] && now - Number(s[1]) < SESSION_MS ? s[0] : String(Math.floor(now / 1000));
    if (consent.analytics_storage === 'granted') cookie('_attrib_s', id + '.' + now, 1);
    return Number(id);
  }

  function track(name, extra) {
    var ev = Object.assign({
      event_id: uuid(), name: name, client_id: clientId(), session_id: sessionId(), timestamp_ms: Date.now(),
      page_location: location.href, page_referrer: document.referrer || undefined, page_title: document.title,
      consent: consent, fbp: cookie('_fbp') || undefined, fbc: cookie('_fbc') || undefined
    }, extra || {});
    var body = JSON.stringify({ events: [ev] });
    // sendBeacon survives page unload; it sends text/plain, which the collector accepts.
    if (!(navigator.sendBeacon && navigator.sendBeacon(URL_, body))) {
      fetch(URL_, { method: 'POST', body: body, keepalive: true, headers: { 'content-type': 'application/json' } });
    }
    return ev.event_id; // pass to the Meta pixel as eventID so Meta dedupes browser and server events
  }

  window.attrib = {
    track: track,
    consent: function (update) { consent = Object.assign({}, consent, update); },
  };
  track('page_view');
})();
