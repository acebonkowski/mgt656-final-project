// The app's one date format in the browser (#121): "Dec 1, 2026".
// Server side: core/dates.py and the |us_date template filter.
(function () {
  "use strict";

  var US_DATE = { month: "short", day: "numeric", year: "numeric" };

  // usDate("2026-12-01") -> "Dec 1, 2026" (a calendar day, no time zone shift).
  // usDate("2026-12-01T19:00:00-05:00") -> the New York day of that moment.
  window.usDate = function (value) {
    if (!value) return "";
    var day = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
    if (day) {
      var date = new Date(Number(day[1]), Number(day[2]) - 1, Number(day[3]));
      return date.toLocaleDateString("en-US", US_DATE);
    }
    var options = Object.assign({ timeZone: "America/New_York" }, US_DATE);
    return new Date(value).toLocaleDateString("en-US", options);
  };
})();
