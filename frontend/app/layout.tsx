import type { Metadata, Viewport } from "next";
import { Atkinson_Hyperlegible_Next, Bricolage_Grotesque } from "next/font/google";
import "./globals.css";

const text = Atkinson_Hyperlegible_Next({ subsets: ["latin"], variable: "--text" });
const display = Bricolage_Grotesque({ subsets: ["latin"], variable: "--display" });

export const metadata: Metadata = {
  title: "Mira, your stress buster",
  description: "A stress buster you can talk to out loud, any time, to let it out and feel lighter.",
};

export const viewport: Viewport = {
  viewportFit: "cover", // the safe-area insets in globals.css need it
  interactiveWidget: "resizes-content", // the page shrinks above the keyboard, so Send stays in sight
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#cfdde8" },
    { media: "(prefers-color-scheme: dark)", color: "#101b33" },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${text.variable} ${display.variable}`}>
      <body>{children}</body>
    </html>
  );
}
