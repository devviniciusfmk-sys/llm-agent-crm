// The static entry always uses the shared, in-memory CRM.
export const siteDemo = document.documentElement.hasAttribute("data-crm-demo");
export const demo = siteDemo || import.meta.env.VITE_FAKE_API === "1";
