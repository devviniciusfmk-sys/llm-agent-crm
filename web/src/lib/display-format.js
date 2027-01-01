const timeOptions = { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" };
const clock = new Intl.DateTimeFormat("en-US", timeOptions);
const calendar = new Intl.DateTimeFormat("en-US", { ...timeOptions, month: "2-digit", day: "2-digit" });
const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

export function money(cents, currency = "USD") {
  if (currency.toUpperCase() === "USD") return dollars.format(cents / 100).replace("$", "US$");
  return new Intl.NumberFormat("en-US", { style: "currency", currency }).format(cents / 100);
}

export const timeShort = (iso) => clock.format(new Date(iso));
export const dateTime = (iso) => calendar.format(new Date(iso));
