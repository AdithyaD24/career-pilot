import type { Metadata } from "next";
import { DM_Sans, Manrope } from "next/font/google";

import { Providers } from "@/components/providers";
import { cn } from "@/lib/utils";

import "./globals.css";

// next/font downloads the fonts at build time and serves them from our own domain:
// no request to Google at runtime and no layout shift while they load.
const dmSans = DM_Sans({ subsets: ["latin"], variable: "--font-dm-sans" });
const manrope = Manrope({ subsets: ["latin"], weight: ["600", "700", "800"], variable: "--font-manrope" });

export const metadata: Metadata = {
  title: "CareerPilot — Job search, organized",
  description: "A focused command center for your next software engineering role."
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    // next-themes sets the "dark" class before React loads, so the server HTML differs by design.
    <html lang="en" className={cn("font-sans", dmSans.variable, manrope.variable)} suppressHydrationWarning>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
