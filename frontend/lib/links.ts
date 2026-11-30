// Client-side format check only; the backend parses and resolves the link for real.
const AMAZON_IN = /^(https?:\/\/)?((www|m)\.)?amazon\.in\/.*(\/dp\/|\/gp\/product\/)[A-Za-z0-9]{10}/;
const AMZN_SHORT = /^(https?:\/\/)?(www\.)?amzn\.in\/\S{3,}/;

export function linkError(link: string): string | null {
  const v = link.trim();
  if (!v) return "Paste an Amazon.in product link.";
  if (AMAZON_IN.test(v) || AMZN_SHORT.test(v)) return null;
  if (/flipkart\.com/i.test(v)) return "Flipkart is not supported yet — paste an Amazon.in link.";
  if (/amazon\.(com|co\.uk|de|ae)/i.test(v)) return "Only Amazon.in links are supported.";
  return "That doesn't look like an Amazon.in product link (…/dp/ASIN or amzn.in/…).";
}
