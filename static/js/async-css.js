/* Promote stylesheets that were loaded with media="print" once parsing is done. */
(function () {
  var links = document.querySelectorAll('link[data-async-css]');
  for (var i = 0; i < links.length; i++) {
    links[i].media = 'all';
  }
})();
