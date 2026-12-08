/* How to change the event (next event on the site):
   1. Edit data/next-event.json only. It is the source of truth for the
      title, date, blurb, news copy, and all links (Meet, Eventbrite, Luma).
   2. Update the hardcoded fallback text in index.html and news/index.html
      (banner, news item, footer link) to match the new JSON, so the pages
      still read correctly if the JSON fetch fails.
   This loader runs on DOMContentLoaded, fetches /data/next-event.json
   (same origin, absolute path), and overwrites the fallback text and
   links from the JSON. If the fetch fails, the hardcoded text stays. */
document.addEventListener('DOMContentLoaded', function () {
  fetch('/data/next-event.json', { cache: 'no-cache' })
    .then(function (r) {
      if (!r.ok) throw new Error('next-event.json returned ' + r.status);
      return r.json();
    })
    .then(function (d) {
      var shortDate = d.date_label.replace(/, \d{4}$/, '');
      document.querySelectorAll('[data-event="banner-text"]').forEach(function (el) {
        el.innerHTML = '<b>Free live event, ' + shortDate + ' at 7pm ET.</b> ' + d.short_blurb;
      });
      document.querySelectorAll('[data-event="banner-link"]').forEach(function (el) {
        el.href = d.eventbrite_url;
      });
      document.querySelectorAll('[data-event="news-date"]').forEach(function (el) {
        el.textContent = d.news_date_label;
      });
      document.querySelectorAll('[data-event="news-title"]').forEach(function (el) {
        el.textContent = d.news_title;
      });
      document.querySelectorAll('[data-event="news-body"]').forEach(function (el) {
        el.innerHTML = d.news_body +
          ' <a class="back" href="' + d.eventbrite_url + '" target="_blank" rel="noopener">Register free on Eventbrite</a>' +
          ' &middot; <a class="back" href="' + d.luma_url + '" target="_blank" rel="noopener">Also on Luma</a>.';
      });
      document.querySelectorAll('[data-event="news-source"]').forEach(function (el) {
        el.href = d.eventbrite_url;
        el.textContent = 'Eventbrite, ' + d.news_date_label;
      });
      document.querySelectorAll('[data-event="news-affects"]').forEach(function (el) {
        el.innerHTML = '<b>How this affects a Muse user:</b> ' + d.news_affects;
      });
      document.querySelectorAll('[data-event="footer-link"]').forEach(function (el) {
        el.href = d.eventbrite_url;
        el.textContent = 'Free live event, ' + shortDate.replace(/^Tue /, '');
      });
    })
    .catch(function () { /* keep the hardcoded fallback text */ });
});
