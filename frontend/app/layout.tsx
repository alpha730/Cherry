import type { Metadata } from "next";
import { Abril_Fatface, Fraunces, Inter, Space_Grotesk } from "next/font/google";
import { LiquidGlassFilters } from "@/components/liquid-glass";
import { ThemeProvider } from "@/components/theme";
import { Toaster } from "@/components/ui/sonner";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter", weight: ["400", "500", "600"] });
const spaceGrotesk = Space_Grotesk({ subsets: ["latin"], variable: "--font-space-grotesk", weight: ["500", "600", "700"] });
// Display serif for headings (Fraunces) and the landing wordmark (Abril Fatface): one theme across the whole site.
const display = Fraunces({ subsets: ["latin"], style: ["normal", "italic"], axes: ["opsz"], variable: "--font-display", display: "swap" });
const wordmark = Abril_Fatface({ subsets: ["latin"], weight: "400", variable: "--font-abril", display: "swap" });

export const metadata: Metadata = {
  title: "Cherry",
  description: "Will AI shopping agents pick your Amazon.in product? Find out why not, and fix it.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${inter.variable} ${spaceGrotesk.variable} ${display.variable} ${wordmark.variable}`} suppressHydrationWarning>
      <body className="landing min-h-screen bg-background font-sans text-foreground antialiased">
        <div aria-hidden className="landing-sky" />
        <LiquidGlassFilters />
        <ThemeProvider>
          {children}
          <Toaster />
        </ThemeProvider>
      </body>
    </html>
  );
}
