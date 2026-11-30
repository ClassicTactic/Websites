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
  // Optional business phone line (never a personal number). Leave empty and
  // every phone link on the site stays hidden; visitors use the message form.
  // Example once you have a line that sends voicemail to email: "(239) 555-0100"
  phone: "",
  city: "Naples, FL",
  buildPrice: "$500",
  hostingPrice: "$25",                    // PLACEHOLDER monthly hosting & care price
  // "Leave a message" form delivery. Web3Forms (free, web3forms.com) emails each
  // message to the address you sign up with. Paste its access key below.
  // Leave the key empty and the form falls back to opening the visitor's email
  // app addressed to `email`.
  formEndpoint: "https://api.web3forms.com/submit",
  formAccessKey: ""                       // PLACEHOLDER Web3Forms access key
};
