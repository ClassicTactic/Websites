(function () {
  var c = window.SITE_CONFIG || {};
  var map = { brand: c.brand, domain: c.domain, email: c.email, phone: c.phone,
              "hosting-price": c.hostingPrice, "build-price": c.buildPrice, city: c.city };
  Object.keys(map).forEach(function (k) {
    if (!map[k]) return;
    document.querySelectorAll("[data-" + k + "]").forEach(function (el) { el.textContent = map[k]; });
  });
  document.querySelectorAll("a[data-mailto]").forEach(function (a) { if (c.email) a.href = "mailto:" + c.email; });
  document.querySelectorAll("a[data-tel]").forEach(function (a) { if (c.phone) a.href = "tel:" + c.phone.replace(/[^\d+]/g, ""); });
  // Phone is optional: only show phone items when a business line is configured.
  document.querySelectorAll("[data-phone-item]").forEach(function (el) { el.hidden = !c.phone; });
  document.querySelectorAll("[data-year]").forEach(function (el) { el.textContent = new Date().getFullYear(); });

  // Mobile nav
  var toggle = document.querySelector(".nav-toggle");
  if (toggle) toggle.addEventListener("click", function () {
    var open = document.body.classList.toggle("nav-open");
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
  });
  document.querySelectorAll(".nav-links a").forEach(function (a) {
    a.addEventListener("click", function () { document.body.classList.remove("nav-open"); });
  });

  // Prefill the business type when arriving from an example page (?type=plumber)
  var params = new URLSearchParams(location.search);
  var type = params.get("type");
  var sel = document.querySelector("#f-type");
  if (type && sel) { Array.prototype.forEach.call(sel.options, function (o) { if (o.value === type) sel.value = type; }); }

  // Inquiry form
  var form = document.querySelector("#inquiry-form");
  if (!form) return;
  var status = form.querySelector(".form-status");
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (form.querySelector("[name=botcheck]").checked) return; // honeypot: only bots tick it
    var key = form.querySelector("[name=access_key]");
    if (key && c.formAccessKey) key.value = c.formAccessKey;
    var data = new FormData(form);
    var body = ["Name: " + data.get("name"), "Business: " + data.get("business"),
      "Type: " + data.get("type"), "Phone: " + data.get("phone"), "Email: " + data.get("email"),
      "Hosting preference: " + data.get("hosting"), "", data.get("message") || ""].join("\n");
    if (c.formEndpoint && c.formAccessKey) {
      status.textContent = "Sending…";
      fetch(c.formEndpoint, { method: "POST", body: data, headers: { Accept: "application/json" } })
        .then(function (r) {
          return r.json().then(function (j) { if (!r.ok || j.success === false) throw new Error(); });
        })
        .then(function () {
          form.reset();
          status.textContent = "Thanks! We got your details and will reply within one business day.";
        })
        .catch(function () { status.textContent = "That didn't go through. Please email us at " + c.email + "."; });
    } else {
      location.href = "mailto:" + c.email + "?subject=" + encodeURIComponent("Website inquiry: " + (data.get("business") || data.get("name"))) +
        "&body=" + encodeURIComponent(body);
      status.textContent = "Your email app should open with your details filled in. If it doesn't, email us at " + c.email + ".";
    }
  });
})();
