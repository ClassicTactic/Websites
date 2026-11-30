/*
 * One place to set the details that are still undecided.
 * Every element with data-brand / data-email / data-phone / data-domain /
 * data-hosting-price on any page is filled in from here when the page loads.
 * The same placeholder text is written into the HTML so pages still read
 * correctly with JavaScript off. When the real values are chosen, change them
 * here AND search-and-replace the placeholders in the HTML for best SEO.
 */
window.SITE_CONFIG = {
  brand: "Storefront Studio",            // business name (chosen 2026-11-30)
  domain: "yourbrand.com",                // PLACEHOLDER domain (likely storefrontstudionaples.com, not registered yet)
  email: "hello@yourbrand.com",           // PLACEHOLDER contact email
  phone: "(239) 555-0100",                // PLACEHOLDER phone (555 = fictional)
  city: "Naples, FL",
  buildPrice: "$500",
  hostingPrice: "$25",                    // PLACEHOLDER monthly hosting & care price
  // Paste a form endpoint here (Formspree, Netlify Forms, Basin, or the
  // pipeline server) to receive inquiries without opening the visitor's mail app.
  // Leave empty and the form falls back to opening an email to `email`.
  formEndpoint: ""
};
