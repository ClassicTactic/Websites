/*
 * Shared banner for the example sites. Include after config.js:
 *   <script src="../../assets/js/demo-bar.js" data-type="plumber"></script>
 * It adds a slim bar saying this is an example, links back to the main site
 * with the business type pre-selected, and stops demo forms from submitting.
 */
(function () {
  var c = window.SITE_CONFIG || {};
  var me = document.currentScript;
  var type = (me && me.getAttribute("data-type")) || "";
  var home = "../../";
  var css = ".yb-demo{position:fixed;left:0;right:0;bottom:0;z-index:9999;display:flex;align-items:center;justify-content:center;gap:14px;flex-wrap:wrap;" +
    "padding:10px 16px;background:#10242f;color:#e8eef1;font:600 14px/1.35 Manrope,system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;box-shadow:0 -6px 20px rgba(0,0,0,.18)}" +
    ".yb-demo a{color:#fff;text-decoration:none}.yb-demo .yb-cta{background:#e2603f;padding:8px 14px;border-radius:999px;font-weight:800;white-space:nowrap}" +
    ".yb-demo .yb-home{opacity:.8;text-decoration:underline}.yb-demo .yb-x{background:none;border:0;color:#9fb2bc;font-size:20px;cursor:pointer;padding:0 4px;line-height:1}" +
    ".yb-spacer{height:64px}.yb-toast{position:fixed;left:50%;bottom:84px;transform:translateX(-50%);z-index:10000;background:#fff;color:#10242f;" +
    "padding:12px 18px;border-radius:10px;box-shadow:0 10px 30px rgba(0,0,0,.25);font:600 14px/1.4 Manrope,system-ui,sans-serif;max-width:min(92vw,440px);text-align:center}" +
    "@media(max-width:600px){.yb-demo{font-size:12.5px;gap:8px;padding:8px 10px}.yb-demo .yb-txt{flex-basis:100%;text-align:center}.yb-spacer{height:96px}}";
  var style = document.createElement("style"); style.textContent = css; document.head.appendChild(style);

  var bar = document.createElement("div");
  bar.className = "yb-demo"; bar.setAttribute("role", "region"); bar.setAttribute("aria-label", "About this example site");
  bar.innerHTML = '<span class="yb-txt">Example site for a fictional business, built by <a class="yb-home" href="' + home + '">' +
    (c.brand || "us") + "</a>.</span>" +
    '<a class="yb-cta" href="' + home + "?type=" + encodeURIComponent(type) + '#contact">Get a site like this for ' + (c.buildPrice || "$500") + " &rarr;</a>" +
    '<a class="yb-home" href="' + home + '#examples">More examples</a>' +
    '<button class="yb-x" aria-label="Hide this bar">&times;</button>';
  var spacer = document.createElement("div"); spacer.className = "yb-spacer";
  document.body.appendChild(spacer); document.body.appendChild(bar);
  bar.querySelector(".yb-x").addEventListener("click", function () { bar.remove(); spacer.remove(); });

  function toast(msg) {
    var t = document.createElement("div"); t.className = "yb-toast"; t.setAttribute("role", "status"); t.textContent = msg;
    document.body.appendChild(t); setTimeout(function () { t.remove(); }, 4200);
  }
  document.querySelectorAll("form").forEach(function (f) {
    f.addEventListener("submit", function (e) {
      e.preventDefault();
      toast("This is a demo form, so nothing was sent. On your real site, messages go straight to your inbox.");
    });
  });
  document.querySelectorAll("a[href^='tel:'], a[data-demo-link]").forEach(function (a) {
    a.addEventListener("click", function (e) {
      e.preventDefault();
      toast("On your real site, this " + (a.href.indexOf("tel:") === 0 ? "button calls your business phone." : "takes customers to your booking or ordering page."));
    });
  });
})();
